# Paper Reference Manager API

Every route this server answers, apart from the pages at /login/*, /join/*, /i/{scope} and /docs/*. Generated from the code by scripts/api_docs.sh: an app's own routes get their docs the same way, and a test fails until they do.

This file is generated: do not edit it. Change the docs next to the handlers and run `scripts/api_docs.sh`.

## Contents

- [Calling the API](#calling-the-api)
- [Errors](#errors)
- [Account](#account)
- [Sign-in](#sign-in)
- [API keys](#api-keys)
- [Admin](#admin)
- [Invite links](#invite-links)
- [Owner](#owner)
- [Monitoring](#monitoring)
- [Code and datasets](#code-and-datasets)
- [Content](#content)
- [Crawl](#crawl)
- [Figures](#figures)
- [Find papers](#find-papers)
- [Google Sheets](#google-sheets)
- [Import](#import)
- [Ingest](#ingest)
- [Instances](#instances)
- [Library](#library)
- [Lists](#lists)
- [Missing papers](#missing-papers)
- [Missing pool](#missing-pool)
- [Research log](#research-log)
- [Review](#review)
- [Saved searches](#saved-searches)
- [Screener](#screener)
- [Summaries](#summaries)
- [Schemas](#schemas)

## Calling the API

| Way in | How |
|---|---|
| Browser session | A browser session. Its POSTs carry csrf_token in the body. The cookie's name is server.cookie_name, with the __Host- prefix while server.secure_cookies is on. |
| API key | An API key, as Authorization: Bearer <id>.<secret>. |

## Errors

An error reply is a JSON object whose `error` says what went wrong.

| Status | Meaning | Body |
|---|---|---|
| 400 | The request was refused as it stands. | [`Error`](#error) |
| 401 | Not signed in. | [`Error`](#error) |
| 403 | Not allowed, or a bad csrf_token. | [`Error`](#error) |
| 404 | No such thing, or this feature is switched off. | [`Error`](#error) |
| 409 | The record has moved on: an undo too late, or a stale edit. | [`Error`](#error) |
| 410 | Gone: a list in the trash, which can still be put back, or an instance that was deleted for good. | [`Error`](#error) |
| 413 | The request body is too large, or over an instance's storage limit. | [`Error`](#error) |
| 429 | Too many requests. | [`Error`](#error) |
| 503 | In maintenance mode, or the instance is being restored. Retry-After says when to try again. | [`Maintenance`](#maintenance) |

## Account

| Method | Path | Summary | Who may call |
|---|---|---|---|
| POST | [`/api/account/library`](#post-apiaccountlibrary) | Read your own library | browser session only, anyone signed in |
| POST | [`/api/account/library/clear`](#post-apiaccountlibraryclear) | Read the server's library again | browser session only, anyone signed in |
| POST | [`/api/account/library/libraries`](#post-apiaccountlibrarylibraries) | Your WebDAV libraries on a server | browser session only, anyone signed in |
| POST | [`/api/account/library/native`](#post-apiaccountlibrarynative) | Keep your library on this server | browser session only, anyone signed in |
| POST | [`/api/account/login-link`](#post-apiaccountlogin-link) | A login link for yourself | browser session or API key, anyone signed in |
| POST | [`/api/account/login-link/cancel`](#post-apiaccountlogin-linkcancel) | Stop your own login link working | browser session or API key, anyone signed in |
| GET | [`/api/account/mendeley`](#get-apiaccountmendeley) | Your Mendeley account | browser session only, anyone signed in |
| POST | [`/api/account/mendeley/auto`](#post-apiaccountmendeleyauto) | Hourly Mendeley sync on or off | browser session only, anyone signed in |
| GET | [`/api/account/mendeley/conflicts`](#get-apiaccountmendeleyconflicts) | Papers waiting for your choice | browser session only, anyone signed in |
| POST | [`/api/account/mendeley/connect`](#post-apiaccountmendeleyconnect) | Connect your Mendeley account | browser session only, anyone signed in |
| POST | [`/api/account/mendeley/disconnect`](#post-apiaccountmendeleydisconnect) | Disconnect your Mendeley account | browser session only, anyone signed in |
| POST | [`/api/account/mendeley/import`](#post-apiaccountmendeleyimport) | Import from Mendeley | browser session only, anyone signed in |
| GET | [`/api/account/mendeley/preview`](#get-apiaccountmendeleypreview) | The kept Mendeley preview | browser session only, anyone signed in |
| POST | [`/api/account/mendeley/preview`](#post-apiaccountmendeleypreview) | Preview a Mendeley import | browser session only, anyone signed in |
| POST | [`/api/account/mendeley/pull`](#post-apiaccountmendeleypull) | Pull from Mendeley now | browser session only, anyone signed in |
| POST | [`/api/account/mendeley/push`](#post-apiaccountmendeleypush) | Push to Mendeley now | browser session only, anyone signed in |
| POST | [`/api/account/mendeley/push-approve`](#post-apiaccountmendeleypush-approve) | Approve the first push | browser session only, anyone signed in |
| POST | [`/api/account/mendeley/push-off`](#post-apiaccountmendeleypush-off) | Turn pushing to Mendeley off | browser session only, anyone signed in |
| POST | [`/api/account/mendeley/push-on`](#post-apiaccountmendeleypush-on) | Turn pushing to Mendeley back on | browser session only, anyone signed in |
| GET | [`/api/account/mendeley/push-preview`](#get-apiaccountmendeleypush-preview) | The kept push preview | browser session only, anyone signed in |
| POST | [`/api/account/mendeley/push-preview`](#post-apiaccountmendeleypush-preview) | Preview the first push to Mendeley | browser session only, anyone signed in |
| POST | [`/api/account/mendeley/resolve`](#post-apiaccountmendeleyresolve) | Settle a paper edited on both sides | browser session only, anyone signed in |
| POST | [`/api/account/mendeley/sync`](#post-apiaccountmendeleysync) | Sync your Mendeley account now | browser session only, anyone signed in |
| POST | [`/api/account/mendeley/two-way`](#post-apiaccountmendeleytwo-way) | Save the two-way sync settings | browser session only, anyone signed in |
| POST | [`/api/account/pin`](#post-apiaccountpin) | Set or clear your PIN | browser session only, anyone signed in |
| POST | [`/api/account/proxy`](#post-apiaccountproxy) | Set your library proxy | browser session only, anyone signed in |
| POST | [`/api/account/proxy/clear`](#post-apiaccountproxyclear) | Forget your library proxy | browser session only, anyone signed in |
| POST | [`/api/account/proxy/cookie`](#post-apiaccountproxycookie) | Keep your proxy cookie fresh | browser session or API key, anyone signed in |
| GET | [`/api/account/proxy/status`](#get-apiaccountproxystatus) | Whether your library proxy is signed in | browser session or API key, anyone signed in |
| POST | [`/api/account/proxy/test`](#post-apiaccountproxytest) | Try your library proxy | browser session only, anyone signed in |
| POST | [`/api/account/rename`](#post-apiaccountrename) | Rename your account | browser session or API key, anyone signed in |
| GET | [`/api/account/sessions`](#get-apiaccountsessions) | Your signed-in devices | browser session or API key, anyone signed in |
| POST | [`/api/account/sessions/revoke-others`](#post-apiaccountsessionsrevoke-others) | Sign out every other device | browser session or API key, anyone signed in |
| POST | [`/api/account/sessions/{session_id}/label`](#post-apiaccountsessionssession_idlabel) | Name one of your devices | browser session or API key, anyone signed in |
| POST | [`/api/account/sessions/{session_id}/revoke`](#post-apiaccountsessionssession_idrevoke) | Sign out one of your devices | browser session or API key, anyone signed in |
| POST | [`/api/account/shortcuts`](#post-apiaccountshortcuts) | Change your keyboard shortcuts | browser session or API key, anyone signed in |
| POST | [`/api/account/sidebar-folds`](#post-apiaccountsidebar-folds) | Choose which screens fold the sidebar away | browser session or API key, anyone signed in |
| POST | [`/api/account/tag-colors`](#post-apiaccounttag-colors) | Choose where your tag colours come from | browser session or API key, anyone signed in |
| POST | [`/api/account/theme`](#post-apiaccounttheme) | Pick your theme | browser session or API key, anyone signed in |
| POST | [`/api/account/themes`](#post-apiaccountthemes) | Replace your own themes | browser session or API key, anyone signed in |
| POST | [`/api/account/two-factor/confirm`](#post-apiaccounttwo-factorconfirm) | Turn two-factor on | browser session only, anyone signed in |
| POST | [`/api/account/two-factor/disable`](#post-apiaccounttwo-factordisable) | Turn two-factor off | browser session only, anyone signed in |
| POST | [`/api/account/two-factor/start`](#post-apiaccounttwo-factorstart) | Begin two-factor setup | browser session only, anyone signed in |
| GET | [`/api/account/view-links`](#get-apiaccountview-links) | Your view links | browser session only, anyone signed in |
| POST | [`/api/account/view-links`](#post-apiaccountview-links) | Make a view link to your account | browser session only, anyone signed in |
| POST | [`/api/account/view-links/{link_id}/revoke`](#post-apiaccountview-linkslink_idrevoke) | Stop one of your view links | browser session only, anyone signed in |
| POST | [`/api/bulk/account/sessions/revoke`](#post-apibulkaccountsessionsrevoke) | Sign out one of your devices, for many at once | browser session or API key, anyone signed in |
| GET | [`/api/changes`](#get-apichanges) | Hear when what a page shows has changed | browser session only, anyone signed in |
| GET | [`/api/language`](#get-apilanguage) | The UI's text | anyone |
| POST | [`/api/logout`](#post-apilogout) | Sign out | browser session or API key, anyone signed in |
| POST | [`/api/logs/events`](#post-apilogsevents) | Record what happened on the page | browser session or API key, anyone signed in |
| GET | [`/api/me`](#get-apime) | Who am I | browser session or API key, anyone signed in |
| GET | [`/api/team`](#get-apiteam) | List team | browser session or API key, anyone signed in |

### POST /api/account/library

Read your own library

Read your ZoteroWebDAV server instead of this server's library: its address, an API key from it, and optionally which WebDAV library. The address and key are checked with one read before they are kept. Lists, review and what is worked out for each paper stay shared.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `key` | string | no | at most 300 characters | An API key from that server (id.secret). Empty keeps the one stored. |
| `library` | string | no | at most 64 characters | Which of your WebDAV libraries to read. Empty: your default one. |
| `url` | string | yes | at most 300 characters | Your ZoteroWebDAV server's address, https://. |

**Reply 200**: Success

[`MyLibrary`](#mylibrary).

### POST /api/account/library/clear

Read the server's library again

Forget your own library's address and key and read this server's library, a choice that is remembered (without one, you read a library kept for you on this server).

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`MyLibrary`](#mylibrary).

### POST /api/account/library/libraries

Your WebDAV libraries on a server

The WebDAV libraries an API key can read on a ZoteroWebDAV server, to choose which one you read. An empty key uses the one stored. Nothing is saved.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `key` | string | no | at most 300 characters | An API key from that server (id.secret). Empty: the one stored. |
| `url` | string | yes | at most 300 characters | Your ZoteroWebDAV server's address, https://. |

**Reply 200**: Success

[`WebDAVLibraries`](#webdavlibraries).

### POST /api/account/library/native

Keep your library on this server

Your own library is kept on this server from now on: papers you send from Zotero or the browser connector are stored here. A ZoteroWebDAV address and key you stored are kept, so you can go back to them; nothing on that server is copied (an admin copies it with manage import-library).

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`MyLibrary`](#mylibrary).

### POST /api/account/login-link

A login link for yourself

A link that signs your own account in on a browser or another device. An API key may ask only if your account let it, from a browser session (POST /api/keys/{key_id}/sign-in); its link works once, for at most 15 minutes.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`create_my_login_link`](mcp.md#create_my_login_link) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `expires_in_minutes` | integer or null | no | 0 to 525600 | 0 never expires. Default auth.login_token_ttl_seconds for a link that works once, auth.multi_use_login_token_ttl_seconds otherwise. |
| `max_uses` | integer or null | no | 0 to 1000 | Sign-ins the link allows: 1-1000, or 0 for unlimited. Default 1. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `expires_at` | string (date-time) or null | yes |  | null when it never expires. |
| `expires_in_seconds` | integer | yes |  | 0 when it never expires. |
| `login_path` | string | yes |  | Path of the login link. A credential: treat it like a password. |
| `max_uses` | integer | yes |  | 0 when unlimited. |
| `unlimited` | boolean | yes |  |  |

### POST /api/account/login-link/cancel

Stop your own login link working

Void your account's live login link without making a new one. Devices it already signed in stay signed in. Answers with removed: 0 or 1.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`cancel_my_login_link`](mcp.md#cancel_my_login_link) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |
| `removed` | integer | yes |  | Links removed: 0 or 1. |

### GET /api/account/mendeley

Your Mendeley account

Whether a Mendeley account is connected, and how its last sync went.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 401, 403, 429, 503 |

**Reply 200**: Success

[`MyMendeley`](#mymendeley).

### POST /api/account/mendeley/auto

Hourly Mendeley sync on or off

Whether your Mendeley account syncs by itself every hour, by the choices of your last import.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `auto` | boolean | yes |  | Whether the account syncs by itself every hour. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`MyMendeley`](#mymendeley).

### GET /api/account/mendeley/conflicts

Papers waiting for your choice

Papers edited both here and in Mendeley, with the two values of each field in question.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 401, 403, 409, 429, 503 |

**Reply 200**: Success

[`MendeleyConflicts`](#mendeleyconflicts).

### POST /api/account/mendeley/connect

Connect your Mendeley account

Starts connecting: answers with Mendeley's consent page, which sends the browser back to this server's /mendeley/callback once you allow it.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`MendeleyConnect`](#mendeleyconnect).

### POST /api/account/mendeley/disconnect

Disconnect your Mendeley account

Forgets the account's sign-in. The papers it brought stay in your library. To withdraw this server's access on Mendeley's side too, remove it under Mendeley's Settings > Connections.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`MyMendeley`](#mymendeley).

### POST /api/account/mendeley/import

Import from Mendeley

Saves your choices (which papers, the folders, the papers left out, hourly or not) and starts an import of everything they allow, in the background. Later syncs keep to the same choices.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `auto` | boolean | no | default `true` | Sync by itself every hour after this, by these choices. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `folders` | map of string | no |  | Mendeley folder id -> a collection key, "new" or "skip". A folder not named: where it went before, else the collection at the same path, else a new one. |
| `papers` | string | yes | one of `all`, `have`, `missing`, `future`, `none` | "all": add papers and fill the ones you have; "have": only fill the ones you have; "missing": only add the ones you do not have; "future": only papers added to Mendeley from now on (the first import with this choice sets "now"); "none": nothing. |
| `unticked` | array of string | no |  | Mendeley document ids to leave out, now and in later syncs. At most 20000. |

**Reply 200**: Success

[`MyMendeley`](#mymendeley).

### GET /api/account/mendeley/preview

The kept Mendeley preview

The last preview: each document and folder and what an import would do with it, your saved choices, and your collections to choose from.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 401, 403, 404, 409, 429, 503 |

**Reply 200**: Success

[`MendeleyPreview`](#mendeleypreview).

### POST /api/account/mendeley/preview

Preview a Mendeley import

Starts working out, in the background, what an import would do: every Mendeley document and folder, and what each would become here. Nothing is written. GET /api/account/mendeley says how it goes; GET /api/account/mendeley/preview has the result.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`MyMendeley`](#mymendeley).

### POST /api/account/mendeley/pull

Pull from Mendeley now

Starts a sync in the background that only brings Mendeley's changes here; nothing is pushed.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`MyMendeley`](#mymendeley).

### POST /api/account/mendeley/push

Push to Mendeley now

Starts a sync in the background that only sends this library's changes to Mendeley. Needs two-way sync switched on and approved.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`MyMendeley`](#mymendeley).

### POST /api/account/mendeley/push-approve

Approve the first push

After looking at the push preview: switches two-way sync on, remembers the papers left out, and starts a sync that pushes. Later syncs push too.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `unticked` | array of string | no |  | Keys of the papers to leave out of the first push (those the preview listed as create). At most 20000. |

**Reply 200**: Success

[`MyMendeley`](#mymendeley).

### POST /api/account/mendeley/push-off

Turn pushing to Mendeley off

Stops sending changes to Mendeley. The approval is kept: turning it on again needs no new preview.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`MyMendeley`](#mymendeley).

### POST /api/account/mendeley/push-on

Turn pushing to Mendeley back on

Switches pushing on again after it was approved once.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`MyMendeley`](#mymendeley).

### GET /api/account/mendeley/push-preview

The kept push preview

The last push preview: each paper and what a push would do with it.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 401, 403, 404, 409, 429, 503 |

**Reply 200**: Success

[`MendeleyPushPreview`](#mendeleypushpreview).

### POST /api/account/mendeley/push-preview

Preview the first push to Mendeley

Starts working out, in the background, what a push would do: nothing is sent and nothing is written. GET /api/account/mendeley says how it goes; GET /api/account/mendeley/push-preview has the result.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`MyMendeley`](#mymendeley).

### POST /api/account/mendeley/resolve

Settle a paper edited on both sides

Says, field by field, whose value stays. Mendeley gets the fields won here; this library gets the ones Mendeley won. ok is false with an error when it was not settled (for example Mendeley changed the paper again: the conflict is kept, read it once more).

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 409, 424, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `choice` | map of string | no |  | By field name: "here" keeps the value here (and sends it to Mendeley), "there" takes Mendeley's. A field not named keeps the value here. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `doc_id` | string | yes |  | The Mendeley document id of the held paper. |

**Reply 200**: Success

[`MendeleyResolve`](#mendeleyresolve).

### POST /api/account/mendeley/sync

Sync your Mendeley account now

Starts a sync in the background by your saved choices, once an import was asked for after a preview. GET /api/account/mendeley says how it goes.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`MyMendeley`](#mymendeley).

### POST /api/account/mendeley/two-way

Save the two-way sync settings

Saves which papers are pushed to Mendeley, what happens to a paper edited on both sides and what happens to a trashed paper. Allowed at any time; it does not switch pushing on.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `conflicts` | string | yes | one of `hold`, `prma`, `mendeley`, `merge` | A paper edited on both sides: "hold" (wait for your choice), "prma" (this server wins), "mendeley" (Mendeley wins) or "merge" (hold only the fields changed on both). |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `deletions` | string | yes | one of `both`, `never`, `to_mendeley` | A paper trashed on one side: "both" (trash it on the other too), "never", or "to_mendeley" (a trash here goes to Mendeley's trash; nothing comes back). |
| `scope` | string | yes | one of `linked_new`, `linked`, `all` | Which papers are pushed: "linked_new" (papers linked to Mendeley, plus papers added here from the first push on), "linked" (only papers linked to Mendeley) or "all" (every paper here). |

**Reply 200**: Success

[`MyMendeley`](#mymendeley).

### POST /api/account/pin

Set or clear your PIN

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `pin` | string | yes |  |  |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `has_pin` | boolean | yes |  |  |
| `ok` | boolean | yes |  |  |

### POST /api/account/proxy

Set your library proxy

The login prefix of your library's proxy (EZproxy) and, optionally, its session cookie, which the Import screen fetches paywalled PDFs with. The cookie is sealed and never sent back.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `cookie` | string | no | at most 4160 characters | The proxy's session cookie as name=value (several joined by ;). Empty keeps the one stored. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `login` | string | no | at most 300 characters | Your library's proxy login prefix, such as https://login.ezproxy.example.edu/login?url=. Empty: the server's. |

**Reply 200**: Success

[`MyProxy`](#myproxy).

### POST /api/account/proxy/clear

Forget your library proxy

Forget your proxy login prefix and its cookie. The Import screen then fetches open-access copies only.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`MyProxy`](#myproxy).

### POST /api/account/proxy/cookie

Keep your proxy cookie fresh

For the PRMA browser connector: the browser's cookies for your library proxy's domain, sent whenever they change, so the Import screen keeps fetching as you. Replaces only your own stored cookie, and only when the proxy lets the new one in; cookies of any other domain are refused. A new session also fetches the PDFs that waited for it.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: The browser connector's; an agent never holds your proxy cookie. |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `cookies` | array of object | yes |  | The browser's cookies for your proxy's domain. Others are refused. |
| `cookies[].domain` | string | yes | at most 255 characters | The cookie's domain, as the browser holds it. |
| `cookies[].name` | string | yes | at most 128 characters |  |
| `cookies[].value` | string | yes | at most 4096 characters |  |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `login` | string | no | at most 300 characters | The login prefix the connector is set to. Used only when you have none, nor has the server. |

**Reply 200**: Success

[`ProxyCookieSync`](#proxycookiesync).

### GET /api/account/proxy/status

Whether your library proxy is signed in

Whether paywalled PDFs can be fetched through your library proxy (EZproxy) right now, checked with the proxy at most once a minute. An agent cannot sign in: when state is ended or none, pass message on to the person. Importing still works meanwhile; the PDFs follow after the sign-in. Never answers with the cookie.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`proxy_status`](mcp.md#proxy_status) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

[`ProxyStatus`](#proxystatus).

### POST /api/account/proxy/test

Try your library proxy

Opens a paywalled paper (doi:10.1038/nature14539) through your proxy with your stored cookie, and says whether the proxy let it through.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`ProxyTest`](#proxytest).

### POST /api/account/rename

Rename your account

Change your own display name (1-80 characters). expect, when given, is the name you think it has now; if someone changed it meanwhile the rename is refused with the current name, so nothing is overwritten unseen.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`rename_account`](mcp.md#rename_account) |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `display_name` | string | yes | 1 to 80 characters |  |
| `expect` | string or null | no |  |  |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `display_name` | string | yes |  |  |
| `ok` | boolean | yes |  |  |

### GET /api/account/sessions

Your signed-in devices

Where your account is signed in, a page at a time: id, when it started and was last seen, the browser, and the name you gave it. Through an API key no device is current. next is the offset of the following page, or null on the last one.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`list_my_sessions`](mcp.md#list_my_sessions) |
| Errors | 400, 401, 403, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `limit` | query | integer | no | 1 to 1000; default `200` | Rows to return. Default 200. |
| `offset` | query | integer | no | at least 0 | Rows to skip: the next value of the previous page. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `next` | integer or null | yes |  | Offset of the next page, or null on the last one. |
| `sessions` | array of [`Session`](#session) | yes |  |  |
| `total` | integer | yes |  |  |

### POST /api/account/sessions/revoke-others

Sign out every other device

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`revoke_my_other_sessions`](mcp.md#revoke_my_other_sessions) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |
| `removed` | integer | yes |  |  |

### POST /api/account/sessions/{session_id}/label

Name one of your devices

Give one of your devices a name (at most 80 characters; empty clears it). expect, when given, is the name you think it has now.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`label_my_session`](mcp.md#label_my_session) |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `session_id` | path | string | yes |  | The device's id, from GET /api/account/sessions or GET /api/admin/users/{user_id}/sessions (list_my_sessions or admin_list_user_sessions over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `expect` | string or null | no |  | The name you think it has. Answers 409 if it has another. |
| `label` | string | yes | at most 80 characters | At most 80 characters. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `label` | string | yes |  |  |
| `ok` | boolean | yes |  |  |

### POST /api/account/sessions/{session_id}/revoke

Sign out one of your devices

End one of your signed-in sessions; that browser has to sign in again.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`revoke_my_session`](mcp.md#revoke_my_session) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `session_id` | path | string | yes |  | The device's id, from GET /api/account/sessions or GET /api/admin/users/{user_id}/sessions (list_my_sessions or admin_list_user_sessions over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/account/shortcuts

Change your keyboard shortcuts

Replace your changed keyboard shortcuts: action name to binding, such as "search": "Mod+K" (Mod is Cmd on a Mac, Ctrl elsewhere). Send the whole set; an empty binding switches a key off, and {} puts every key back to its default.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`set_shortcuts`](mcp.md#set_shortcuts) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `shortcuts` | map of string | yes |  | Action name to binding, such as "search": "Mod+K". Mod is Cmd on a Mac and Ctrl elsewhere. Only changed shortcuts are listed; an empty binding switches that key off. Replaces the whole set; {} puts every key back to its default. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |
| `shortcuts` | map of string | yes |  |  |

### POST /api/account/sidebar-folds

Choose which screens fold the sidebar away

On these screens the sidebar folds away once you scroll down, on a wide window, and is back on the next screen you open. None by default. Send the whole set.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`set_sidebar_folds`](mcp.md#set_sidebar_folds) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `screens` | array of string | yes |  | Screen names, as in "lists", "figures" or "paper". Replaces the whole set; [] keeps the sidebar where it is on every screen. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |
| `screens` | array of string | yes |  |  |

### POST /api/account/tag-colors

Choose where your tag colours come from

Tags on lists are coloured from Wright State's palette (wsu), or from a gradient of the theme you use (theme). Only how you see them: what a list stores is unchanged.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`set_tag_colors`](mcp.md#set_tag_colors) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `mode` | string | yes | one of `wsu`, `theme` | wsu: Wright State's palette (the default). theme: a gradient from the accent to the second colour of the theme you use. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `mode` | string | yes |  |  |
| `ok` | boolean | yes |  |  |

### POST /api/account/theme

Pick your theme

Switch to another theme from your list (or the defaults), by its id.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`set_theme`](mcp.md#set_theme) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `theme_id` | string | yes |  | A theme's id. Empty for the first in the list. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |
| `theme_id` | string | yes |  |  |

### POST /api/account/themes

Replace your own themes

Replace your whole list of color themes (1 to 40) and pick the one you use. themes: null goes back to following the app's defaults. A theme is the Theme schema in the API reference (config/api.json): id, name, mode light|dark, accent, second, and optional colors as #rrggbb.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`set_themes`](mcp.md#set_themes) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `builtins` | integer | no |  | Which built-in themes this list has seen: the highest since in Theme.builtIn (static/js/theme.js) when it was saved. Built-in themes added after that join the list the browser shows. Left out: 0, the first ones. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `theme_id` | string | no |  | The theme you use. |
| `themes` | array of [`Theme`](#theme) or null | no |  | Your whole list, 1 to 40 themes. null goes back to following the app's defaults. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |
| `theme_id` | string | yes |  |  |
| `themes` | array of [`Theme`](#theme) or null | yes |  | What you now see; null while the built-in themes apply. |
| `themes_builtins` | integer | yes |  | Which built-in themes that list has seen (see builtins on POST /api/account/themes). |
| `themes_custom` | boolean | yes |  |  |

### POST /api/account/two-factor/confirm

Turn two-factor on

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `code` | string | yes |  |  |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `recovery_codes` | array of string | yes |  |  |

### POST /api/account/two-factor/disable

Turn two-factor off

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `code` | string | yes |  |  |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/account/two-factor/start

Begin two-factor setup

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `secret` | string | yes |  |  |

### GET /api/account/view-links

Your view links

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 401, 403, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `links` | array of [`ViewLink`](#viewlink) | yes |  | Newest first, revoked and expired ones included for 30 days. |

### POST /api/account/view-links

Make a view link to your account

A link that shows your account to whoever opens it, read-only, with no sign-in. It lasts 7 days and any number of visits unless you say otherwise. The path is shown only now.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `auto_open` | boolean | no |  | Open the view as soon as the link is visited, without the visitor pressing Open view. Needs max_uses 0 (unlimited). Default false. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `expires_in_minutes` | integer or null | no | 0 to 525600 | 0 never expires. Default 10080 (7 days). |
| `label` | string | no | at most 80 characters | What the link is for, shown in the list of links. At most 80 characters. |
| `max_uses` | integer or null | no | 0 to 1000 | Visits the link allows: 1-1000, or 0 (the default) for unlimited. |
| `show_banner` | boolean | no |  | Show the visitor a banner saying whose account this is, read-only, with a Stop viewing button. Default false: the view is read-only either way, with nothing saying so. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `link` | [`ViewLink`](#viewlink) | yes |  |  |
| `view_path` | string | yes |  | Path of the view link. Anyone holding it sees the account read-only: treat it like a password. Shown only now. |

### POST /api/account/view-links/{link_id}/revoke

Stop one of your view links

The link stops working, and every view it has open ends.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `link_id` | path | string | yes | 1 to 64 characters | The link's id, from the list of the account's view links. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ended` | integer | yes |  | Views it had open, now ended. |
| `link` | [`ViewLink`](#viewlink) | yes |  |  |

### POST /api/bulk/account/sessions/revoke

Sign out one of your devices, for many at once

Runs POST /api/account/sessions/{session_id}/revoke once per item: items holds each one's id and fields, shared the fields they have in common (an item's own win). Each runs as that route would, in order, and one failing does not stop the rest; the reply says how each went. At most 100 items.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`revoke_my_session_bulk`](mcp.md#revoke_my_session_bulk) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `items` | array of object | yes |  | One entry per thing to change: its id, and any field that differs from shared. |
| `items[].session_id` | string | yes |  | The device's id, from GET /api/account/sessions or GET /api/admin/users/{user_id}/sessions (list_my_sessions or admin_list_user_sessions over MCP). |
| `shared` | object | no |  | Fields every item gets, unless the item sets its own. |

**Reply 200**: Success

[`BulkReply`](#bulkreply).

### GET /api/changes

Hear when what a page shows has changed

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `topics` | query | string | no |  | The topics this page watches, comma-separated: lower-case words like jobs or files, at most 32. |

**Reply 200**: Success

Text, as `text/event-stream`.

### GET /api/language

The UI's text

|  |  |
|---|---|
| Who may call | anyone |
| Errors | 429, 503 |

**Reply 200**: Success

An empty object.

### POST /api/logout

Sign out

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: Ends a browser session; a key has none to end. |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/logs/events

Record what happened on the page

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: The browser's own activity reports (track.js), not an action. |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `events` | array of object | yes |  |  |
| `tab` | string | yes |  |  |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `accepted` | integer | yes |  |  |

### GET /api/me

Who am I

The account this API key belongs to, the role it acts with (role -- never higher than the key's own scope), and the account's own role.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`whoami`](mcp.md#whoami) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

[`Me`](#me).

### GET /api/team

List team

People with an active account, a page at a time: id and display name.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`list_team`](mcp.md#list_team) |
| Errors | 400, 401, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `limit` | query | integer | no | 1 to 1000; default `200` | Rows to return. Default 200. |
| `offset` | query | integer | no | at least 0 | Rows to skip: the next value of the previous page. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `members` | array of [`Member`](#member) | yes |  |  |
| `next` | integer or null | yes |  | Offset of the next page, or null on the last one. |
| `total` | integer | yes |  |  |

## Sign-in

| Method | Path | Summary | Who may call |
|---|---|---|---|
| POST | [`/api/login`](#post-apilogin) | Redeem a login link | anyone |
| POST | [`/api/login/two-factor`](#post-apilogintwo-factor) | Finish a sign-in with a code | anyone |
| POST | [`/api/view`](#post-apiview) | Open a view link | anyone |

### POST /api/login

Redeem a login link

|  |  |
|---|---|
| Who may call | anyone |
| Errors | 400, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `credential` | string | yes |  |  |

**Reply 200**: Success

[`SignIn`](#signin).

### POST /api/login/two-factor

Finish a sign-in with a code

|  |  |
|---|---|
| Who may call | anyone |
| Errors | 400, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `challenge` | string | yes |  |  |
| `code` | string | yes |  |  |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/view

Open a view link

Opens the account a view link shows, read-only, in this browser. Any session the browser held ends first. A view never asks for a two-factor code: it can change nothing. With auto, a link made without auto_open answers 409 and spends nothing.

|  |  |
|---|---|
| Who may call | anyone |
| Errors | 400, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `auto` | boolean | no |  |  |
| `credential` | string | yes |  |  |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

## API keys

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/admin/keys`](#get-apiadminkeys) | Every key in the app | browser session only, admins |
| POST | [`/api/admin/keys`](#post-apiadminkeys) | Create a key that acts as someone else | browser session only, admins |
| POST | [`/api/admin/keys/{key_id}/delete`](#post-apiadminkeyskey_iddelete) | Delete anyone's key | browser session only, admins |
| POST | [`/api/admin/keys/{key_id}/expiry`](#post-apiadminkeyskey_idexpiry) | Change when anyone's key expires | browser session only, admins |
| POST | [`/api/admin/keys/{key_id}/rename`](#post-apiadminkeyskey_idrename) | Rename anyone's key | browser session only, admins |
| POST | [`/api/admin/keys/{key_id}/restore`](#post-apiadminkeyskey_idrestore) | Undo deleting anyone's key | browser session only, admins |
| POST | [`/api/admin/keys/{key_id}/revoke`](#post-apiadminkeyskey_idrevoke) | Revoke anyone's key | browser session or API key, admins |
| GET | [`/api/admin/users/{user_id}/keys`](#get-apiadminusersuser_idkeys) | An account's keys | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/keys`](#post-apiadminusersuser_idkeys) | Make a key for an account | browser session or API key, admins |
| GET | [`/api/keys`](#get-apikeys) | Your API keys | browser session only, anyone signed in |
| POST | [`/api/keys`](#post-apikeys) | Create an API key | browser session only, anyone signed in |
| POST | [`/api/keys/self/mint`](#post-apikeysselfmint) | Make a short-lived key for an agent | API key only, anyone signed in |
| POST | [`/api/keys/self/revoke`](#post-apikeysselfrevoke) | Revoke the calling key | API key only, anyone signed in |
| POST | [`/api/keys/self/rotate`](#post-apikeysselfrotate) | Rotate the calling key | API key only, anyone signed in |
| POST | [`/api/keys/{key_id}/delete`](#post-apikeyskey_iddelete) | Delete one of your keys | browser session only, anyone signed in |
| POST | [`/api/keys/{key_id}/expiry`](#post-apikeyskey_idexpiry) | Change when one of your keys expires | browser session only, anyone signed in |
| POST | [`/api/keys/{key_id}/mint-keys`](#post-apikeyskey_idmint-keys) | Let one of your keys make keys | browser session only, anyone signed in |
| POST | [`/api/keys/{key_id}/rename`](#post-apikeyskey_idrename) | Rename one of your keys | browser session only, anyone signed in |
| POST | [`/api/keys/{key_id}/restore`](#post-apikeyskey_idrestore) | Undo deleting one of your keys | browser session only, anyone signed in |
| POST | [`/api/keys/{key_id}/revoke`](#post-apikeyskey_idrevoke) | Revoke one of your keys | browser session only, anyone signed in |
| POST | [`/api/keys/{key_id}/rotate`](#post-apikeyskey_idrotate) | Rotate one of your keys | browser session only, anyone signed in |
| POST | [`/api/keys/{key_id}/sign-in`](#post-apikeyskey_idsign-in) | Let one of your keys make sign-in links | browser session only, anyone signed in |

### GET /api/admin/keys

Every key in the app

|  |  |
|---|---|
| Who may call | browser session only, admins |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `limit` | query | integer | no | 1 to 1000; default `200` | Rows to return. Default 200. |
| `offset` | query | integer | no | at least 0 | Rows to skip: the next value of the previous page. |
| `q` | query | string | no |  | Keep keys whose name or owner contains this, in any case. |
| `live` | query | string | no | one of `true` | Leave out revoked and expired keys. |
| `sort` | query | string | no | one of `display_name`, `name`, `role`, `last_used_at`, `expires_at`, `created_at` | Field to sort the whole list by. Rows without it go last. |
| `dir` | query | string | no | one of `asc`, `desc` | Default asc. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `keys` | array of [`APIKey`](#apikey) | yes |  |  |
| `next` | integer or null | yes |  | Offset of the next page, or null on the last one. |
| `total` | integer | yes |  |  |

### POST /api/admin/keys

Create a key that acts as someone else

Any admin may do this for an ordinary user, and only the owner for another admin. Nobody may do it for the owner. The key records who made it and shows that to the person it acts as.

|  |  |
|---|---|
| Who may call | browser session only, admins |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `expires_in_days` | integer or null | no | 0 to 3650 | Absent or null: the configured default. 0: never expires. |
| `name` | string | yes | 1 to 80 characters |  |
| `role` | string | no | one of `admin`, `user`, `viewer`; default `user` |  |
| `user_id` | integer | yes | at least 1 |  |

**Reply 201**: Success

[`NewAPIKey`](#newapikey).

### POST /api/admin/keys/{key_id}/delete

Delete anyone's key

|  |  |
|---|---|
| Who may call | browser session only, admins |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key_id` | path | string | yes |  | The key's id, from GET /api/keys (GET /api/admin/keys for anyone's). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/admin/keys/{key_id}/expiry

Change when anyone's key expires

|  |  |
|---|---|
| Who may call | browser session only, admins |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key_id` | path | string | yes |  | The key's id, from GET /api/keys (GET /api/admin/keys for anyone's). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `expires_in_days` | integer | yes | 0 to 3650 | Counted from now. 0 means it never expires. |

**Reply 200**: Success

[`APIKey`](#apikey).

### POST /api/admin/keys/{key_id}/rename

Rename anyone's key

|  |  |
|---|---|
| Who may call | browser session only, admins |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key_id` | path | string | yes |  | The key's id, from GET /api/keys (GET /api/admin/keys for anyone's). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `expect` | string or null | no |  | The name you think it has. Answers 409 if it has another. |
| `name` | string | yes | 1 to 80 characters | 1-80 characters. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `name` | string | yes |  |  |
| `ok` | boolean | yes |  |  |

### POST /api/admin/keys/{key_id}/restore

Undo deleting anyone's key

|  |  |
|---|---|
| Who may call | browser session only, admins |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key_id` | path | string | yes |  | The key's id, from GET /api/keys (GET /api/admin/keys for anyone's). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`APIKey`](#apikey).

### POST /api/admin/keys/{key_id}/revoke

Revoke anyone's key

Stops the key at once, and every key it made, down the chain. Needs a browser session or a key with may_mint_keys (any other key gets 403 key_minting_off), which may not revoke the owner's keys.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | None, HTTP only: Manages API keys, which no MCP tool does. |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key_id` | path | string | yes |  | The key's id, from GET /api/keys (GET /api/admin/keys for anyone's). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### GET /api/admin/users/{user_id}/keys

An account's keys

One account's keys, revoked and expired ones included, newest first. Each row says which key minted it (minted_by_key, empty when a person made it). Needs a browser session or a key with may_mint_keys; any other key gets 403 key_minting_off. Follows the owner ladder: nobody lists the owner's keys this way, and only the owner lists another admin's.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | None, HTTP only: Manages API keys, which no MCP tool does. |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `keys` | array of [`APIKey`](#apikey) | yes |  |  |

### POST /api/admin/users/{user_id}/keys

Make a key for an account

Needs a browser session or a key the owner allowed to make keys (may_mint_keys); any other key gets 403 key_minting_off. The role is capped at the account's own; expires_in_days is required (1-365). Never for the owner. The new key records the key that made it, can never make keys or sign-in links itself, and is revoked when that key is revoked or deleted. Answers with the key and its credential, shown only now.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | None, HTTP only: Makes an API key, which no MCP tool does. |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `expires_in_days` | integer | yes | 1 to 365 | Required: 1-365. A minted key always expires. |
| `name` | string | yes | 1 to 80 characters |  |
| `role` | string | yes | one of `admin`, `user`, `viewer` | Capped at the account's own role. |

**Reply 201**: Success

[`NewAPIKey`](#newapikey).

### GET /api/keys

Your API keys

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `limit` | query | integer | no | 1 to 1000; default `200` | Rows to return. Default 200. |
| `offset` | query | integer | no | at least 0 | Rows to skip: the next value of the previous page. |
| `q` | query | string | no |  | Keep keys whose name contains this, in any case. |
| `live` | query | string | no | one of `true` | Leave out revoked and expired keys. |
| `sort` | query | string | no | one of `name`, `role`, `last_used_at`, `expires_at`, `created_at` | Field to sort the whole list by. Rows without it go last. |
| `dir` | query | string | no | one of `asc`, `desc` | Default asc. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `keys` | array of [`APIKey`](#apikey) | yes |  |  |
| `next` | integer or null | yes |  | Offset of the next page, or null on the last one. |
| `total` | integer | yes |  |  |

### POST /api/keys

Create an API key

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `expires_in_days` | integer or null | no | 0 to 3650 | Absent or null: the configured default. 0: never expires. |
| `name` | string | yes | 1 to 80 characters |  |
| `role` | string | no | one of `admin`, `user`, `viewer`; default `user` |  |

**Reply 201**: Success

[`NewAPIKey`](#newapikey).

### POST /api/keys/self/mint

Make a short-lived key for an agent

Makes an agent key: acts as the same account as the calling key, an hour by default (expires_in_minutes, 1-1440, never past the calling key's expiry), with the calling key's role or a lower one. Use it to call this HTTP API directly, with Authorization: Bearer <credential>, for bulk work, large data or a route that has no MCP tool. It is revoked with the calling key, cannot make agent keys itself, and a key holds at most 5 live ones. Answers the key and its credential (shown only now), the server's base_url, the API reference's address and the address that revokes it.

|  |  |
|---|---|
| Who may call | API key only, anyone signed in |
| MCP tool | [`mint_api_key`](mcp.md#mint_api_key) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `expires_in_minutes` | integer or null | no | 1 to 1440 | 1-1440 (24 hours). Default 60. Never later than the calling key's own expiry. |
| `name` | string | no | at most 80 characters | A label for the key list. Default: Agent key. |
| `role` | string | no | one of `admin`, `user`, `viewer` | Default: the calling key's role. May be lower, never higher. |

**Reply 201**: Success

[`AgentKey`](#agentkey).

### POST /api/keys/self/revoke

Revoke the calling key

Revokes the calling key at once, with the keys, login links and invite links it made. A viewer key may call it.

|  |  |
|---|---|
| Who may call | API key only, anyone signed in |
| MCP tool | None, HTTP only: Revokes the calling key: over MCP it would end the connection's own key. |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/keys/self/rotate

Rotate the calling key

Gives the calling key a new secret and answers its new credential, shown only now. The old secret stops working at once. The key's id, name, role, grants, lineage and expiry stay as they are, so the keys and links it made keep working; rotating never extends the expiry. A viewer key may call it.

|  |  |
|---|---|
| Who may call | API key only, anyone signed in |
| MCP tool | None, HTTP only: Makes an API key's credential, which no MCP tool does. |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`RotatedKey`](#rotatedkey).

### POST /api/keys/{key_id}/delete

Delete one of your keys

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key_id` | path | string | yes |  | The key's id, from GET /api/keys (GET /api/admin/keys for anyone's). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/keys/{key_id}/expiry

Change when one of your keys expires

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key_id` | path | string | yes |  | The key's id, from GET /api/keys (GET /api/admin/keys for anyone's). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `expires_in_days` | integer | yes | 0 to 3650 | Counted from now. 0 means it never expires. |

**Reply 200**: Success

[`APIKey`](#apikey).

### POST /api/keys/{key_id}/mint-keys

Let one of your keys make keys

The owner or an instance admin, on one of your own admin-role keys. When on, the key may make keys for other accounts (never the owner's) through POST /api/admin/users/{user_id}/keys, list them, and revoke them. Each key it makes records it, and revoking or deleting this key revokes them all.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key_id` | path | string | yes |  | The key's id, from GET /api/keys (GET /api/admin/keys for anyone's). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `may_mint_keys` | boolean | yes |  | true lets this key make, list and revoke other accounts' keys, each recording this key and revoked with it. |

**Reply 200**: Success

[`APIKey`](#apikey).

### POST /api/keys/{key_id}/rename

Rename one of your keys

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key_id` | path | string | yes |  | The key's id, from GET /api/keys (GET /api/admin/keys for anyone's). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `expect` | string or null | no |  | The name you think it has. Answers 409 if it has another. |
| `name` | string | yes | 1 to 80 characters | 1-80 characters. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `name` | string | yes |  |  |
| `ok` | boolean | yes |  |  |

### POST /api/keys/{key_id}/restore

Undo deleting one of your keys

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key_id` | path | string | yes |  | The key's id, from GET /api/keys (GET /api/admin/keys for anyone's). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`APIKey`](#apikey).

### POST /api/keys/{key_id}/revoke

Revoke one of your keys

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key_id` | path | string | yes |  | The key's id, from GET /api/keys (GET /api/admin/keys for anyone's). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/keys/{key_id}/rotate

Rotate one of your keys

The owner only: gives one of the owner's own keys a new secret and answers its new credential, shown only now. The old secret stops working at once; nothing else about the key changes.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key_id` | path | string | yes |  | The key's id, from GET /api/keys (GET /api/admin/keys for anyone's). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`RotatedKey`](#rotatedkey).

### POST /api/keys/{key_id}/sign-in

Let one of your keys make sign-in links

Off by default. When on, the key may ask POST /api/account/login-link for a link that signs your account in on a browser, which then can do everything you can, including what keys may not. The link works once, for at most 15 minutes.

|  |  |
|---|---|
| Who may call | browser session only, anyone signed in |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key_id` | path | string | yes |  | The key's id, from GET /api/keys (GET /api/admin/keys for anyone's). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `may_sign_in` | boolean | yes |  | true lets the key make a login link for your account: one that works once, for at most 15 minutes. |

**Reply 200**: Success

[`APIKey`](#apikey).

## Admin

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/admin/mirrors`](#get-apiadminmirrors) | Mirrors between accounts | browser session or API key, admins |
| POST | [`/api/admin/mirrors`](#post-apiadminmirrors) | Mirror one account's data into another | browser session or API key, admins |
| POST | [`/api/admin/mirrors/{mirror_id}/delete`](#post-apiadminmirrorsmirror_iddelete) | End a mirror | browser session or API key, admins |
| POST | [`/api/admin/mirrors/{mirror_id}/sync`](#post-apiadminmirrorsmirror_idsync) | Bring a mirror up to date now | browser session or API key, admins |
| GET | [`/api/admin/theme-defaults`](#get-apiadmintheme-defaults) | Default themes | browser session or API key, admins |
| POST | [`/api/admin/theme-defaults`](#post-apiadmintheme-defaults) | Replace the default themes | browser session or API key, admins |
| GET | [`/api/admin/users`](#get-apiadminusers) | List users | browser session or API key, admins |
| POST | [`/api/admin/users`](#post-apiadminusers) | Create an account | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/cancel-login-link`](#post-apiadminusersuser_idcancel-login-link) | Stop an account's login link working | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/copy-from`](#post-apiadminusersuser_idcopy-from) | Copy another account's data into this one | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/delete`](#post-apiadminusersuser_iddelete) | Delete an account | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/disabled`](#post-apiadminusersuser_iddisabled) | Disable or enable a user | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/expiry`](#post-apiadminusersuser_idexpiry) | Set when an account expires | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/export`](#post-apiadminusersuser_idexport) | Export an account's data to move it | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/import`](#post-apiadminusersuser_idimport) | Import an account's data from another instance | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/reissue-login`](#post-apiadminusersuser_idreissue-login) | A new login link for an account | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/rename`](#post-apiadminusersuser_idrename) | Rename someone | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/reset-two-factor`](#post-apiadminusersuser_idreset-two-factor) | Turn off an account's two-factor | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/revoke-access`](#post-apiadminusersuser_idrevoke-access) | Revoke a user's access | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/role`](#post-apiadminusersuser_idrole) | Change an account's role | browser session or API key, admins |
| GET | [`/api/admin/users/{user_id}/sessions`](#get-apiadminusersuser_idsessions) | An account's signed-in devices | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/sessions/{session_id}/revoke`](#post-apiadminusersuser_idsessionssession_idrevoke) | Sign out one of an account's devices | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/theme`](#post-apiadminusersuser_idtheme) | Give an account a theme | browser session or API key, admins |
| GET | [`/api/admin/users/{user_id}/view-links`](#get-apiadminusersuser_idview-links) | An account's view links | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/view-links`](#post-apiadminusersuser_idview-links) | Make a view link to an account | browser session or API key, admins |
| POST | [`/api/admin/users/{user_id}/view-links/{link_id}/revoke`](#post-apiadminusersuser_idview-linkslink_idrevoke) | Stop an account's view link | browser session or API key, admins |
| POST | [`/api/bulk/admin/users/cancel-login-link`](#post-apibulkadminuserscancel-login-link) | Stop an account's login link working, for many at once | browser session or API key, admins |
| POST | [`/api/bulk/admin/users/delete`](#post-apibulkadminusersdelete) | Delete an account, for many at once | browser session or API key, admins |
| POST | [`/api/bulk/admin/users/disabled`](#post-apibulkadminusersdisabled) | Disable or enable a user, for many at once | browser session or API key, admins |
| POST | [`/api/bulk/admin/users/reset-two-factor`](#post-apibulkadminusersreset-two-factor) | Turn off an account's two-factor, for many at once | browser session or API key, admins |
| POST | [`/api/bulk/admin/users/revoke-access`](#post-apibulkadminusersrevoke-access) | Revoke a user's access, for many at once | browser session or API key, admins |
| POST | [`/api/bulk/admin/users/role`](#post-apibulkadminusersrole) | Change an account's role, for many at once | browser session or API key, admins |
| POST | [`/api/bulk/admin/users/sessions/revoke`](#post-apibulkadminuserssessionsrevoke) | Sign out one of an account's devices, for many at once | browser session or API key, admins |

### GET /api/admin/mirrors

Mirrors between accounts

Every mirror, or with user_id only those that account is on, with each one's last sync, its report and any error.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_list_mirrors`](mcp.md#admin_list_mirrors) |
| Errors | 400, 401, 403, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | query | integer | no | at least 0 | Only the mirrors this account is on, either side. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `mirrors` | array of [`Mirror`](#mirror) | yes |  |  |

### POST /api/admin/mirrors

Mirror one account's data into another

Copies what from_user_id makes in the app to to_user_id, and keeps the copies current: new records, changes and deletes follow within about a minute. two_way mirrors to_user_id's back as well; when a record changed on both sides, the later change wins. Records that arrived through a mirror are never mirrored onward. The parts are copy-from's (themes and shortcuts are not mirrored); the refusals are copy-from's, plus 409 when the two accounts already have a mirror. The first sync runs now, and the reply carries its report.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_create_mirror`](mcp.md#admin_create_mirror) |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `from_user_id` | integer | yes | at least 1 | The account whose data is mirrored. |
| `on_name_clash` | string | no | one of `suffix`, `merge`, `skip` | A record whose name the other account already has: suffix (the default) copies it with " (from <name>)" added; skip leaves it out. merge is suffix here. |
| `to_user_id` | integer | yes | at least 1 | The account that receives the copies. |
| `two_way` | boolean | no |  | Mirror to_user_id's data back to from_user_id too. When a record changed on both sides, the later change wins. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `mirror` | [`Mirror`](#mirror) or null | yes |  |  |

### POST /api/admin/mirrors/{mirror_id}/delete

End a mirror

The mirror stops. Its copies stay, as ordinary records of the account they are in, unless remove_copies is true.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_delete_mirror`](mcp.md#admin_delete_mirror) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `mirror_id` | path | integer | yes | at least 1 | The mirror's id, from GET /api/admin/mirrors (admin_list_mirrors over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `remove_copies` | boolean | no |  | Delete the copies the mirror made too. Without it they stay, as ordinary records of the account they are in. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |
| `removed` | integer | yes |  | Copies deleted (remove_copies). |

### POST /api/admin/mirrors/{mirror_id}/sync

Bring a mirror up to date now

Runs the mirror's sync now and answers with it; the sync also runs on its own every 30 seconds or so.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_sync_mirror`](mcp.md#admin_sync_mirror) |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `mirror_id` | path | integer | yes | at least 1 | The mirror's id, from GET /api/admin/mirrors (admin_list_mirrors over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `mirror` | [`Mirror`](#mirror) or null | yes |  |  |

### GET /api/admin/theme-defaults

Default themes

The theme list everyone without their own list sees. themes is null while the built-in ones apply.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_get_theme_defaults`](mcp.md#admin_get_theme_defaults) |
| Errors | 401, 403, 404, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `builtins` | integer | yes |  | Which built-in themes that list has seen (see builtins on POST /api/account/themes). |
| `themes` | array of [`Theme`](#theme) or null | yes |  | null while the built-in themes apply. |

### POST /api/admin/theme-defaults

Replace the default themes

Replace the theme list everyone without their own list sees, 1 to 40 themes in the Theme schema of the API reference. null puts the built-in themes back.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_set_theme_defaults`](mcp.md#admin_set_theme_defaults) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `builtins` | integer | no |  | Which built-in themes this list has seen: the highest since in Theme.builtIn (static/js/theme.js) when it was saved. Built-in themes added after that join the list the browser shows. Left out: 0, the first ones. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `themes` | array of [`Theme`](#theme) or null | no |  | 1 to 40 themes. null goes back to the built-in ones. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `builtins` | integer | yes |  | Which built-in themes that list has seen (see builtins on POST /api/account/themes). |
| `ok` | boolean | yes |  |  |
| `themes` | array of [`Theme`](#theme) or null | yes |  |  |

### GET /api/admin/users

List users

Accounts, a page at a time, including disabled ones, with each one's role and which is the owner. next is the offset of the following page, or null on the last one.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_list_users`](mcp.md#admin_list_users) |
| Errors | 400, 401, 403, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `limit` | query | integer | no | 1 to 1000; default `200` | Rows to return. Default 200. |
| `offset` | query | integer | no | at least 0 | Rows to skip: the next value of the previous page. |
| `q` | query | string | no |  | Keep accounts whose name or username contains this, in any case. |
| `sort` | query | string | no | one of `display_name`, `role`, `disabled`, `created_at` | Field to sort the whole list by. Rows without it go last. |
| `dir` | query | string | no | one of `asc`, `desc` | Default asc. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `next` | integer or null | yes |  | Offset of the next page, or null on the last one. |
| `total` | integer | yes |  |  |
| `users` | array of [`User`](#user) | yes |  |  |

### POST /api/admin/users

Create an account

Make a new account and its first login link, to hand to the person. role is admin, user or viewer (reads only). account_expires_at, when given, is when the account stops working. Answers with user_id and the link.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_create_user`](mcp.md#admin_create_user) |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `account_expires_at` | string (date-time) or null | no |  | When the account stops working (RFC 3339). Left out: never. expires_in_minutes is the login link's expiry, not this. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `display_name` | string | yes | 1 to 80 characters |  |
| `expires_in_minutes` | integer or null | no | 0 to 525600 | 0 never expires. Default auth.login_token_ttl_seconds for a link that works once, auth.multi_use_login_token_ttl_seconds otherwise. |
| `kind` | string | no | one of `person`, `service`; default `person` | person, the default. service is refused (403 service_account): a service account is made by Connect on the owner's API keys screen. |
| `max_uses` | integer or null | no | 0 to 1000 | Sign-ins the link allows: 1-1000, or 0 for unlimited. Default 1. |
| `role` | string | yes | one of `admin`, `user`, `viewer` |  |

**Reply 201**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `expires_at` | string (date-time) or null | yes |  | null when it never expires. |
| `expires_in_seconds` | integer | yes |  | 0 when it never expires. |
| `login_path` | string | yes |  | Path of the login link. A credential: treat it like a password. |
| `max_uses` | integer | yes |  | 0 when unlimited. |
| `unlimited` | boolean | yes |  |  |
| `user_id` | integer | yes |  |  |

### POST /api/admin/users/{user_id}/cancel-login-link

Stop an account's login link working

Void an account's live login link without making a new one: a link that went somewhere it should not have.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_cancel_login_link`](mcp.md#admin_cancel_login_link) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |
| `removed` | integer | yes |  | Links removed: 0 or 1. |

### POST /api/admin/users/{user_id}/copy-from

Copy another account's data into this one

Copies what from_user_id made in the app (its themes and shortcuts, its files, and the app's own records) to user_id, as new records, in one step: all of it or none. Sessions, API keys, login and invite links, webhooks, the password, the PIN and two-factor are never copied. Themes and shortcuts are copied only to an account with none of its own. 409 when either account is the owner, an owner seat or a service account; the owner rule applies to both accounts. dry_run says what would be copied and writes nothing.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_copy_user_data`](mcp.md#admin_copy_user_data) |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `dry_run` | boolean | no |  | Say what would be copied, and write nothing. |
| `from_user_id` | integer | yes | at least 1 | The account whose data is copied. user_id, in the path, receives the copy. |
| `on_name_clash` | string | no | one of `suffix`, `merge`, `skip` | A record whose name the target already has: suffix (the default) copies it with " (from <source's name>)" added; merge puts its items into the target's record of that name where the part supports it, and is suffix elsewhere; skip leaves it out. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `dry_run` | boolean | yes |  |  |
| `not_copied` | array of [`UserDataNotCopied`](#userdatanotcopied) | yes |  | The kinds of record this app never copies, and why: records shared between people. |
| `parts` | array of [`UserDataPart`](#userdatapart) | yes |  | What each part copied, in the order the app registered them. |

### POST /api/admin/users/{user_id}/delete

Delete an account

Remove an account for good, with its sessions, login link and API keys.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_delete_user`](mcp.md#admin_delete_user) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `moved` | boolean | no |  | true once the account moved to another instance and the import there answered: each kind of record then removes here what the move took along (AUTH-89). |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |
| `removed` | [`Revoked`](#revoked) | yes |  |  |

### POST /api/admin/users/{user_id}/disabled

Disable or enable a user

Switch an account off (disabled: true) or back on (false). Disabling signs it out everywhere and voids its live login link; its API keys stop working while it is off. Reversible. The owner and your own account cannot be disabled.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_set_user_disabled`](mcp.md#admin_set_user_disabled) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `disabled` | boolean | yes |  |  |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/admin/users/{user_id}/expiry

Set when an account expires

expires_at is when the account stops working (RFC 3339), or null for never. Once it passes the account counts as disabled: sign-in, its sessions and its keys stop, and housekeeping disables it and revokes its access. A later expiry does not re-enable an account housekeeping already disabled. It must be in the future. The owner's account never expires, nobody sets their own, and only the owner sets an admin's.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_set_user_expiry`](mcp.md#admin_set_user_expiry) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `expires_at` | string (date-time) or null | yes |  | When the account stops working (RFC 3339), or null for never. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `expires_at` | string (date-time) or null | yes |  | null when it never expires. |
| `ok` | boolean | yes |  |  |

### POST /api/admin/users/{user_id}/export

Export an account's data to move it

Everything the account made in the app (its themes and shortcuts, its files, and the app's own records), as one bundle for POST /api/admin/users/{user_id}/import on another instance of this app. Read from one snapshot and streamed as it is made. Sessions, API keys, login, invite and view links, webhooks, mirrors, the password, the PIN and two-factor never leave. Nothing changes here: moving is export, import, then deleting this account. The bundle holds the account's data in the clear, so whoever relays it keeps it no longer than the import takes. 409 for the owner, an owner seat or a service account; the owner rule applies.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | None, HTTP only: a transfer bundle is a binary stream |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: The bundle: a gzip'd tar of manifest.json, files/<file id> and parts/<part>.jsonl

Raw bytes, as `application/x-transfer+gzip`.

### POST /api/admin/users/{user_id}/import

Import an account's data from another instance

The body is a bundle from POST /api/admin/users/{user_id}/export on another instance of this app, sent as it came; it is exempt from server.body_limit_bytes and capped at transfer.max_bytes, as sent and as unpacked (413 too_large). Every record arrives as a new one of user_id's, with a new id, in one step: all of it or none. Themes and shortcuts arrive only in an account with none of its own. 400 bad_bundle for a bundle that is not well formed; 409 format_unsupported, app_mismatch or unknown_part for one this app cannot read; 413 instance_quota when the files would pass the instance's storage. 409 for the owner, an owner seat or a service account; the owner rule applies. dry_run=true reads it all and writes nothing.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | None, HTTP only: a transfer bundle is a binary stream |
| Errors | 400, 401, 403, 404, 409, 413, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |
| `on_name_clash` | query | string | no |  | A record whose name the account already has: suffix (the default) imports it with " (from <exported account's name>)" added; merge puts its items into the account's record of that name where the part supports it, and is suffix elsewhere; skip leaves it out. |
| `dry_run` | query | string | no |  | true reads the whole bundle and says what would be imported, and writes nothing; false (the default) imports it. |
| `X-CSRF-Token` | header | string | no |  | From GET /api/me. Browser sessions only. |

**Request body**

Raw bytes, as `application/x-transfer+gzip`.

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `dry_run` | boolean | yes |  |  |
| `not_transferred` | array of [`UserDataNotCopied`](#userdatanotcopied) | yes |  | The kinds of record that did not move, and why: shared between people, or not transferable yet. |
| `parts` | array of [`TransferPart`](#transferpart) | yes |  | What each part imported, in the order the app registered them. |

### POST /api/admin/users/{user_id}/reissue-login

A new login link for an account

For someone who lost their device or their link: a fresh login link for their account.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_reissue_login`](mcp.md#admin_reissue_login) |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `expires_in_minutes` | integer or null | no | 0 to 525600 | 0 never expires. Default auth.login_token_ttl_seconds for a link that works once, auth.multi_use_login_token_ttl_seconds otherwise. |
| `max_uses` | integer or null | no | 0 to 1000 | Sign-ins the link allows: 1-1000, or 0 for unlimited. Default 1. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `expires_at` | string (date-time) or null | yes |  | null when it never expires. |
| `expires_in_seconds` | integer | yes |  | 0 when it never expires. |
| `login_path` | string | yes |  | Path of the login link. A credential: treat it like a password. |
| `max_uses` | integer | yes |  | 0 when unlimited. |
| `unlimited` | boolean | yes |  |  |

### POST /api/admin/users/{user_id}/rename

Rename someone

Change another account's display name (1-80 characters). Only the owner, or an instance admin, renames an admin. expect, when given, is the name you think it has now; if it changed meanwhile the rename is refused with the current name.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_rename_user`](mcp.md#admin_rename_user) |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `display_name` | string | yes | 1 to 80 characters | 1-80 characters. |
| `expect` | string or null | no |  | The name you think they have. Answers 409 if it is another. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `display_name` | string | yes |  |  |
| `ok` | boolean | yes |  |  |

### POST /api/admin/users/{user_id}/reset-two-factor

Turn off an account's two-factor

For someone who lost both their phone and their recovery codes: switches their two-factor sign-in off so a login link lets them in again. Only the owner resets an admin's; the owner's is reset from a shell.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_reset_two_factor`](mcp.md#admin_reset_two_factor) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/admin/users/{user_id}/revoke-access

Revoke a user's access

For an account that may be compromised: ends every session and voids its live login link and every API key it holds, at once.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_revoke_access`](mcp.md#admin_revoke_access) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |
| `revoked` | [`Revoked`](#revoked) | yes |  |  |

### POST /api/admin/users/{user_id}/role

Change an account's role

Make an account an admin, an ordinary user, or a viewer, who may read but change nothing. Only the owner takes an admin's rights away; the owner is always an admin, and nobody changes their own role. Becoming an admin ends the account's sessions and live login link. Inside an instance, only the owner makes or unmakes an instance_admin, and an instance_admin may take an admin's rights away.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_set_user_role`](mcp.md#admin_set_user_role) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `role` | string | yes | one of `instance_admin`, `admin`, `user`, `viewer` |  |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |
| `role` | string | yes |  |  |

### GET /api/admin/users/{user_id}/sessions

An account's signed-in devices

Where an account is signed in: every session, with when it started and was last seen. Addresses are shown to the owner and service accounts only. Nobody sees the owner's, and only the owner sees another admin's.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_list_user_sessions`](mcp.md#admin_list_user_sessions) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |
| `limit` | query | integer | no | 1 to 1000; default `200` | Rows to return. Default 200. |
| `offset` | query | integer | no | at least 0 | Rows to skip: the next value of the previous page. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `next` | integer or null | yes |  | Offset of the next page, or null on the last one. |
| `sessions` | array of [`Session`](#session) | yes |  |  |
| `total` | integer | yes |  |  |

### POST /api/admin/users/{user_id}/sessions/{session_id}/revoke

Sign out one of an account's devices

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_revoke_user_session`](mcp.md#admin_revoke_user_session) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |
| `session_id` | path | string | yes |  | The device's id, from GET /api/account/sessions or GET /api/admin/users/{user_id}/sessions (list_my_sessions or admin_list_user_sessions over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/admin/users/{user_id}/theme

Give an account a theme

Put one theme (the Theme schema) on another account and make it the one it uses. It starts from the list the account sees now (its own, else the defaults, else the built-in ones), replaces the theme with the same id or adds it at the end (at most 40), and saves that as the account's own list. Only the owner does this to an admin, and nobody to the owner.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_set_user_theme`](mcp.md#admin_set_user_theme) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `theme` | [`Theme`](#theme) | yes |  | The theme to put on the account and make its pick, in the Theme schema. One with the same id replaces it. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |
| `theme_id` | string | yes |  | The theme the account now uses. |

### GET /api/admin/users/{user_id}/view-links

An account's view links

The account's view links, newest first, with what each allows and whether it still opens the account. Revoked and expired ones stay listed for 30 days.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_list_view_links`](mcp.md#admin_list_view_links) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `links` | array of [`ViewLink`](#viewlink) | yes |  | Newest first, revoked and expired ones included for 30 days. |

### POST /api/admin/users/{user_id}/view-links

Make a view link to an account

A link that shows the account to whoever opens it, read-only, with no sign-in: what the person sees, minus their sign-in settings. It lasts 7 days and any number of visits unless you say otherwise. The owner rule applies; an owner seat and a service account have none. The path is shown only now.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_create_view_link`](mcp.md#admin_create_view_link) |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `auto_open` | boolean | no |  | Open the view as soon as the link is visited, without the visitor pressing Open view. Needs max_uses 0 (unlimited). Default false. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `expires_in_minutes` | integer or null | no | 0 to 525600 | 0 never expires. Default 10080 (7 days). |
| `label` | string | no | at most 80 characters | What the link is for, shown in the list of links. At most 80 characters. |
| `max_uses` | integer or null | no | 0 to 1000 | Visits the link allows: 1-1000, or 0 (the default) for unlimited. |
| `show_banner` | boolean | no |  | Show the visitor a banner saying whose account this is, read-only, with a Stop viewing button. Default false: the view is read-only either way, with nothing saying so. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `link` | [`ViewLink`](#viewlink) | yes |  |  |
| `view_path` | string | yes |  | Path of the view link. Anyone holding it sees the account read-only: treat it like a password. Shown only now. |

### POST /api/admin/users/{user_id}/view-links/{link_id}/revoke

Stop an account's view link

The link stops working, and every view it has open ends. The owner rule applies.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_revoke_view_link`](mcp.md#admin_revoke_view_link) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `user_id` | path | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |
| `link_id` | path | string | yes | 1 to 64 characters | The link's id, from the list of the account's view links. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ended` | integer | yes |  | Views it had open, now ended. |
| `link` | [`ViewLink`](#viewlink) | yes |  |  |

### POST /api/bulk/admin/users/cancel-login-link

Stop an account's login link working, for many at once

Runs POST /api/admin/users/{user_id}/cancel-login-link once per item: items holds each one's id and fields, shared the fields they have in common (an item's own win). Each runs as that route would, in order, and one failing does not stop the rest; the reply says how each went. At most 100 items.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_cancel_login_link_bulk`](mcp.md#admin_cancel_login_link_bulk) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `items` | array of object | yes |  | One entry per thing to change: its id, and any field that differs from shared. |
| `items[].user_id` | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |
| `shared` | object | no |  | Fields every item gets, unless the item sets its own. |

**Reply 200**: Success

[`BulkReply`](#bulkreply).

### POST /api/bulk/admin/users/delete

Delete an account, for many at once

Runs POST /api/admin/users/{user_id}/delete once per item: items holds each one's id and fields, shared the fields they have in common (an item's own win). Each runs as that route would, in order, and one failing does not stop the rest; the reply says how each went. At most 100 items.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_delete_user_bulk`](mcp.md#admin_delete_user_bulk) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `items` | array of object | yes |  | One entry per thing to change: its id, and any field that differs from shared. |
| `items[].moved` | boolean | no |  | true once the account moved to another instance and the import there answered: each kind of record then removes here what the move took along (AUTH-89). |
| `items[].user_id` | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |
| `shared` | object | no |  | Fields every item gets, unless the item sets its own. |
| `shared.moved` | boolean | no |  | true once the account moved to another instance and the import there answered: each kind of record then removes here what the move took along (AUTH-89). |

**Reply 200**: Success

[`BulkReply`](#bulkreply).

### POST /api/bulk/admin/users/disabled

Disable or enable a user, for many at once

Runs POST /api/admin/users/{user_id}/disabled once per item: items holds each one's id and fields, shared the fields they have in common (an item's own win). Each runs as that route would, in order, and one failing does not stop the rest; the reply says how each went. At most 100 items.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_set_user_disabled_bulk`](mcp.md#admin_set_user_disabled_bulk) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `items` | array of object | yes |  | One entry per thing to change: its id, and any field that differs from shared. |
| `items[].disabled` | boolean | no |  |  |
| `items[].user_id` | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |
| `shared` | object | no |  | Fields every item gets, unless the item sets its own. |
| `shared.disabled` | boolean | no |  |  |

**Reply 200**: Success

[`BulkReply`](#bulkreply).

### POST /api/bulk/admin/users/reset-two-factor

Turn off an account's two-factor, for many at once

Runs POST /api/admin/users/{user_id}/reset-two-factor once per item: items holds each one's id and fields, shared the fields they have in common (an item's own win). Each runs as that route would, in order, and one failing does not stop the rest; the reply says how each went. At most 100 items.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_reset_two_factor_bulk`](mcp.md#admin_reset_two_factor_bulk) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `items` | array of object | yes |  | One entry per thing to change: its id, and any field that differs from shared. |
| `items[].user_id` | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |
| `shared` | object | no |  | Fields every item gets, unless the item sets its own. |

**Reply 200**: Success

[`BulkReply`](#bulkreply).

### POST /api/bulk/admin/users/revoke-access

Revoke a user's access, for many at once

Runs POST /api/admin/users/{user_id}/revoke-access once per item: items holds each one's id and fields, shared the fields they have in common (an item's own win). Each runs as that route would, in order, and one failing does not stop the rest; the reply says how each went. At most 100 items.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_revoke_access_bulk`](mcp.md#admin_revoke_access_bulk) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `items` | array of object | yes |  | One entry per thing to change: its id, and any field that differs from shared. |
| `items[].user_id` | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |
| `shared` | object | no |  | Fields every item gets, unless the item sets its own. |

**Reply 200**: Success

[`BulkReply`](#bulkreply).

### POST /api/bulk/admin/users/role

Change an account's role, for many at once

Runs POST /api/admin/users/{user_id}/role once per item: items holds each one's id and fields, shared the fields they have in common (an item's own win). Each runs as that route would, in order, and one failing does not stop the rest; the reply says how each went. At most 100 items.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_set_user_role_bulk`](mcp.md#admin_set_user_role_bulk) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `items` | array of object | yes |  | One entry per thing to change: its id, and any field that differs from shared. |
| `items[].role` | string | no | one of `instance_admin`, `admin`, `user`, `viewer` |  |
| `items[].user_id` | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |
| `shared` | object | no |  | Fields every item gets, unless the item sets its own. |
| `shared.role` | string | no | one of `instance_admin`, `admin`, `user`, `viewer` |  |

**Reply 200**: Success

[`BulkReply`](#bulkreply).

### POST /api/bulk/admin/users/sessions/revoke

Sign out one of an account's devices, for many at once

Runs POST /api/admin/users/{user_id}/sessions/{session_id}/revoke once per item: items holds each one's id and fields, shared the fields they have in common (an item's own win). Each runs as that route would, in order, and one failing does not stop the rest; the reply says how each went. At most 100 items.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_revoke_user_session_bulk`](mcp.md#admin_revoke_user_session_bulk) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `items` | array of object | yes |  | One entry per thing to change: its id, and any field that differs from shared. |
| `items[].session_id` | string | yes |  | The device's id, from GET /api/account/sessions or GET /api/admin/users/{user_id}/sessions (list_my_sessions or admin_list_user_sessions over MCP). |
| `items[].user_id` | integer | yes | at least 1 | The account's id, from GET /api/admin/users (admin_list_users over MCP). |
| `shared` | object | no |  | Fields every item gets, unless the item sets its own. |

**Reply 200**: Success

[`BulkReply`](#bulkreply).

## Invite links

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/admin/invite-links`](#get-apiadmininvite-links) | List invite links | browser session or API key, admins |
| POST | [`/api/admin/invite-links`](#post-apiadmininvite-links) | Create an invite link | browser session or API key, admins |
| POST | [`/api/admin/invite-links/{link_id}/delete`](#post-apiadmininvite-linkslink_iddelete) | Delete an invite link | browser session or API key, admins |
| POST | [`/api/admin/invite-links/{link_id}/limits`](#post-apiadmininvite-linkslink_idlimits) | Change an invite link's places and expiry | browser session or API key, admins |
| POST | [`/api/admin/invite-links/{link_id}/rename`](#post-apiadmininvite-linkslink_idrename) | Rename an invite link | browser session or API key, admins |
| POST | [`/api/admin/invite-links/{link_id}/restore`](#post-apiadmininvite-linkslink_idrestore) | Undo deleting an invite link | browser session or API key, admins |
| POST | [`/api/admin/invite-links/{link_id}/revoke`](#post-apiadmininvite-linkslink_idrevoke) | Switch off an invite link | browser session or API key, admins |
| POST | [`/api/admin/invite-links/{link_id}/switch-on`](#post-apiadmininvite-linkslink_idswitch-on) | Switch an invite link back on | browser session or API key, admins |
| POST | [`/api/bulk/admin/invite-links/delete`](#post-apibulkadmininvite-linksdelete) | Delete an invite link, for many at once | browser session or API key, admins |
| POST | [`/api/bulk/admin/invite-links/restore`](#post-apibulkadmininvite-linksrestore) | Undo deleting an invite link, for many at once | browser session or API key, admins |
| POST | [`/api/bulk/admin/invite-links/revoke`](#post-apibulkadmininvite-linksrevoke) | Switch off an invite link, for many at once | browser session or API key, admins |
| POST | [`/api/bulk/admin/invite-links/switch-on`](#post-apibulkadmininvite-linksswitch-on) | Switch an invite link back on, for many at once | browser session or API key, admins |
| POST | [`/api/join/claim`](#post-apijoinclaim) | Sign in as an existing account | anyone |
| POST | [`/api/join/create`](#post-apijoincreate) | Join as a new account | anyone |
| POST | [`/api/join/info`](#post-apijoininfo) | What an invite link is | anyone |
| POST | [`/api/join/match`](#post-apijoinmatch) | Accounts matching a name | anyone |

### GET /api/admin/invite-links

List invite links

Group invite links, a page at a time: label, places used and left, expiry, and whether each still works. The links themselves are never shown again after creation. next is the offset of the following page, or null on the last one.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_list_invite_links`](mcp.md#admin_list_invite_links) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `limit` | query | integer | no | 1 to 1000; default `200` | Rows to return. Default 200. |
| `offset` | query | integer | no | at least 0 | Rows to skip: the next value of the previous page. |
| `q` | query | string | no |  | Keep links whose label or maker contains this, in any case. |
| `sort` | query | string | no | one of `label`, `used`, `expires_at` | Field to sort the whole list by. Rows without it go last. |
| `dir` | query | string | no | one of `asc`, `desc` | Default asc. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `invite_links` | array of [`InviteLink`](#invitelink) | yes |  |  |
| `next` | integer or null | yes |  | Offset of the next page, or null on the last one. |
| `total` | integer | yes |  |  |

### POST /api/admin/invite-links

Create an invite link

One link for a group: each person who opens it joins as a new account with role (user, the default, or viewer), up to max_uses people, for days days.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_create_invite_link`](mcp.md#admin_create_invite_link) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `days` | integer | yes | 1 to 365 |  |
| `label` | string | yes | 1 to 80 characters |  |
| `max_uses` | integer | yes | 1 to 1000 |  |
| `role` | string | no | one of `user`, `viewer`; default `user` | The role each person who joins gets: user, or viewer (reads only). |

**Reply 201**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `created_by` | integer | yes |  |  |
| `created_by_name` | string | no |  |  |
| `expires_at` | string (date-time) | yes |  |  |
| `id` | string | yes |  |  |
| `join_path` | string | yes |  | The link to hand out, shown in this response only. A credential: treat it like a password. |
| `label` | string | yes |  |  |
| `live` | boolean | yes |  |  |
| `max_uses` | integer | yes |  |  |
| `remaining` | integer | yes |  |  |
| `revoked` | boolean | yes |  |  |
| `role` | string | yes | one of `user`, `viewer` | The role each person who joins gets. |
| `used` | integer | yes |  |  |

### POST /api/admin/invite-links/{link_id}/delete

Delete an invite link

Take an invite link off the list and stop it working. The accounts it made stay.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_delete_invite_link`](mcp.md#admin_delete_invite_link) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `link_id` | path | string | yes |  | The link's id, from GET /api/admin/invite-links (admin_list_invite_links over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/admin/invite-links/{link_id}/limits

Change an invite link's places and expiry

Set how many people the link may take in (never fewer than have joined) and, when days is given, a new expiry counted from now. The link then counts as this key's: revoking the key switches it off.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_set_invite_link_limits`](mcp.md#admin_set_invite_link_limits) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `link_id` | path | string | yes |  | The link's id, from GET /api/admin/invite-links (admin_list_invite_links over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `days` | integer or null | no | 1 to 365 | Counted from now. Leave out to keep the expiry. |
| `max_uses` | integer | yes | 1 to 1000 | Not fewer than have joined. |

**Reply 200**: Success

[`InviteLink`](#invitelink).

### POST /api/admin/invite-links/{link_id}/rename

Rename an invite link

Change the label people see on an invite link's join page (1-80 characters). expect, when given, is the label you think it has now.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_rename_invite_link`](mcp.md#admin_rename_invite_link) |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `link_id` | path | string | yes |  | The link's id, from GET /api/admin/invite-links (admin_list_invite_links over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `expect` | string or null | no |  | The label you think it has. Answers 409 if it has another. |
| `label` | string | yes | 1 to 80 characters | 1-80 characters. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `label` | string | yes |  |  |
| `ok` | boolean | yes |  |  |

### POST /api/admin/invite-links/{link_id}/restore

Undo deleting an invite link

Bring back an invite link deleted in the last few minutes, working as before. The link then counts as this key's: revoking the key switches it off.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_restore_invite_link`](mcp.md#admin_restore_invite_link) |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `link_id` | path | string | yes |  | The link's id, from GET /api/admin/invite-links (admin_list_invite_links over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`InviteLink`](#invitelink).

### POST /api/admin/invite-links/{link_id}/revoke

Switch off an invite link

Stop an invite link from letting anyone else join or sign in through it. Accounts it already made keep working. Cannot be switched back on.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_revoke_invite_link`](mcp.md#admin_revoke_invite_link) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `link_id` | path | string | yes |  | The link's id, from GET /api/admin/invite-links (admin_list_invite_links over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/admin/invite-links/{link_id}/switch-on

Switch an invite link back on

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_switch_on_invite_link`](mcp.md#admin_switch_on_invite_link) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `link_id` | path | string | yes |  | The link's id, from GET /api/admin/invite-links (admin_list_invite_links over MCP). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`InviteLink`](#invitelink).

### POST /api/bulk/admin/invite-links/delete

Delete an invite link, for many at once

Runs POST /api/admin/invite-links/{link_id}/delete once per item: items holds each one's id and fields, shared the fields they have in common (an item's own win). Each runs as that route would, in order, and one failing does not stop the rest; the reply says how each went. At most 100 items.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_delete_invite_link_bulk`](mcp.md#admin_delete_invite_link_bulk) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `items` | array of object | yes |  | One entry per thing to change: its id, and any field that differs from shared. |
| `items[].link_id` | string | yes |  | The link's id, from GET /api/admin/invite-links (admin_list_invite_links over MCP). |
| `shared` | object | no |  | Fields every item gets, unless the item sets its own. |

**Reply 200**: Success

[`BulkReply`](#bulkreply).

### POST /api/bulk/admin/invite-links/restore

Undo deleting an invite link, for many at once

Runs POST /api/admin/invite-links/{link_id}/restore once per item: items holds each one's id and fields, shared the fields they have in common (an item's own win). Each runs as that route would, in order, and one failing does not stop the rest; the reply says how each went. At most 100 items.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_restore_invite_link_bulk`](mcp.md#admin_restore_invite_link_bulk) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `items` | array of object | yes |  | One entry per thing to change: its id, and any field that differs from shared. |
| `items[].link_id` | string | yes |  | The link's id, from GET /api/admin/invite-links (admin_list_invite_links over MCP). |
| `shared` | object | no |  | Fields every item gets, unless the item sets its own. |

**Reply 200**: Success

[`BulkReply`](#bulkreply).

### POST /api/bulk/admin/invite-links/revoke

Switch off an invite link, for many at once

Runs POST /api/admin/invite-links/{link_id}/revoke once per item: items holds each one's id and fields, shared the fields they have in common (an item's own win). Each runs as that route would, in order, and one failing does not stop the rest; the reply says how each went. At most 100 items.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_revoke_invite_link_bulk`](mcp.md#admin_revoke_invite_link_bulk) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `items` | array of object | yes |  | One entry per thing to change: its id, and any field that differs from shared. |
| `items[].link_id` | string | yes |  | The link's id, from GET /api/admin/invite-links (admin_list_invite_links over MCP). |
| `shared` | object | no |  | Fields every item gets, unless the item sets its own. |

**Reply 200**: Success

[`BulkReply`](#bulkreply).

### POST /api/bulk/admin/invite-links/switch-on

Switch an invite link back on, for many at once

Runs POST /api/admin/invite-links/{link_id}/switch-on once per item: items holds each one's id and fields, shared the fields they have in common (an item's own win). Each runs as that route would, in order, and one failing does not stop the rest; the reply says how each went. At most 100 items.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`admin_switch_on_invite_link_bulk`](mcp.md#admin_switch_on_invite_link_bulk) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `items` | array of object | yes |  | One entry per thing to change: its id, and any field that differs from shared. |
| `items[].link_id` | string | yes |  | The link's id, from GET /api/admin/invite-links (admin_list_invite_links over MCP). |
| `shared` | object | no |  | Fields every item gets, unless the item sets its own. |

**Reply 200**: Success

[`BulkReply`](#bulkreply).

### POST /api/join/claim

Sign in as an existing account

|  |  |
|---|---|
| Who may call | anyone |
| Errors | 400, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `credential` | string | yes |  |  |
| `display_name` | string | no |  |  |
| `pin` | string | no |  |  |
| `user_id` | integer | no |  |  |

**Reply 200**: Success

[`Joined`](#joined).

### POST /api/join/create

Join as a new account

|  |  |
|---|---|
| Who may call | anyone |
| Errors | 400, 403, 404, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `credential` | string | yes |  |  |
| `display_name` | string | no |  |  |
| `pin` | string | no |  |  |
| `user_id` | integer | no |  |  |

**Reply 201**: Success

[`Joined`](#joined).

### POST /api/join/info

What an invite link is

|  |  |
|---|---|
| Who may call | anyone |
| Errors | 400, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `credential` | string | yes |  |  |
| `display_name` | string | no |  |  |
| `pin` | string | no |  |  |
| `user_id` | integer | no |  |  |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `label` | string | yes |  |  |
| `remaining` | integer | yes |  |  |

### POST /api/join/match

Accounts matching a name

|  |  |
|---|---|
| Who may call | anyone |
| Errors | 400, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `credential` | string | yes |  |  |
| `display_name` | string | no |  |  |
| `pin` | string | no |  |  |
| `user_id` | integer | no |  |  |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `can_create` | boolean | yes |  |  |
| `matches` | array of object | yes |  |  |
| `matches[].display_name` | string | yes |  |  |
| `matches[].has_pin` | boolean | yes |  |  |
| `matches[].id` | integer | yes |  |  |

## Owner

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/owner/jobs`](#get-apiownerjobs) | Background jobs | browser session only, the owner |
| POST | [`/api/owner/jobs/{name}/run`](#post-apiownerjobsnamerun) | Run a job now | browser session only, the owner |
| POST | [`/api/owner/library/mend-keys`](#post-apiownerlibrarymend-keys) | Mend the remote library's keys | browser session only, the owner |
| GET | [`/api/owner/logs/days`](#get-apiownerlogsdays) | The days on record | browser session only, instance admins and the owner |
| GET | [`/api/owner/logs/days/{date}`](#get-apiownerlogsdaysdate) | One day's entries | browser session only, instance admins and the owner |
| POST | [`/api/owner/logs/days/{date}/delete`](#post-apiownerlogsdaysdatedelete) | Delete one day | browser session only, the owner |
| GET | [`/api/owner/logs/days/{date}/download`](#get-apiownerlogsdaysdatedownload) | One day's entries as a file | browser session only, instance admins and the owner |
| GET | [`/api/owner/logs/ip-names`](#get-apiownerlogsip-names) | What the owner calls addresses | browser session only, instance admins and the owner |
| POST | [`/api/owner/logs/ip-names`](#post-apiownerlogsip-names) | Name an address or a range, or rename one | browser session only, instance admins and the owner |
| POST | [`/api/owner/logs/ip-names/delete`](#post-apiownerlogsip-namesdelete) | Take a name off an address or a range | browser session only, instance admins and the owner |
| POST | [`/api/owner/logs/prune`](#post-apiownerlogsprune) | Apply the retention rules now | browser session only, the owner |
| GET | [`/api/owner/logs/stream`](#get-apiownerlogsstream) | New log entries as they happen | browser session only, instance admins and the owner |
| GET | [`/api/owner/portal`](#get-apiownerportal) | ProjectPortal's accounts | browser session only, the owner |
| POST | [`/api/owner/portal/connect`](#post-apiownerportalconnect) | Connect ProjectPortal | browser session only, the owner |
| POST | [`/api/owner/portal/disconnect`](#post-apiownerportaldisconnect) | Disconnect ProjectPortal | browser session only, the owner |
| POST | [`/api/owner/portal/owner-sign-in`](#post-apiownerportalowner-sign-in) | Let ProjectPortal sign you in | browser session only, the owner |
| GET | [`/api/owner/settings`](#get-apiownersettings) | config.yaml, as a form | browser session only, the owner |
| POST | [`/api/owner/settings`](#post-apiownersettings) | Save settings | browser session only, the owner |
| POST | [`/api/portal/owner-login-link`](#post-apiportalowner-login-link) | A login link for the owner, for ProjectPortal | API key only, admins |

### GET /api/owner/jobs

Background jobs

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 404, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `jobs` | array of [`Job`](#job) | yes |  |  |

### POST /api/owner/jobs/{name}/run

Run a job now

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `name` | path | string | yes |  | The job's name, from GET /api/owner/jobs. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 202**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/owner/library/mend-keys

Mend the remote library's keys

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `mode` | string | no | default `plan` | plan: pair the records only; dry_run: also ask the server what it would do; apply: move them. |

**Reply 200**: Success

[`MendReport`](#mendreport).

### GET /api/owner/logs/days

The days on record

|  |  |
|---|---|
| Who may call | browser session only, instance admins and the owner |
| Errors | 400, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `q` | query | string | no |  | The Logs screen's search. |

**Reply 200**: Success

[`LogDays`](#logdays).

### GET /api/owner/logs/days/{date}

One day's entries

|  |  |
|---|---|
| Who may call | browser session only, instance admins and the owner |
| Errors | 400, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `date` | path | string | yes |  | The day's date, from GET /api/owner/logs/days. |
| `q` | query | string | no |  | The Logs screen's search. |
| `before` | query | integer or null | no | at least 0 |  |
| `limit` | query | integer | no | 1 to 1000; default `200` | Rows to return. Default 200. |

**Reply 200**: Success

[`LogDay`](#logday).

### POST /api/owner/logs/days/{date}/delete

Delete one day

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `date` | path | string | yes |  | The day's date, from GET /api/owner/logs/days. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `deleted` | boolean | yes |  |  |

### GET /api/owner/logs/days/{date}/download

One day's entries as a file

|  |  |
|---|---|
| Who may call | browser session only, instance admins and the owner |
| Errors | 400, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `date` | path | string | yes |  | The day's date, from GET /api/owner/logs/days. |

**Reply 200**: Success

Text, as `application/x-ndjson`.

### GET /api/owner/logs/ip-names

What the owner calls addresses

|  |  |
|---|---|
| Who may call | browser session only, instance admins and the owner |
| Errors | 403, 404, 429, 503 |

**Reply 200**: Success

[`IPNames`](#ipnames).

### POST /api/owner/logs/ip-names

Name an address or a range, or rename one

|  |  |
|---|---|
| Who may call | browser session only, instance admins and the owner |
| Errors | 400, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `name` | string | yes | 1 to 80 characters |  |
| `target` | string | yes | e.g. `10.0.0.0/24` | An address, or a range such as 10.0.0.0/24. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `name` | string | yes |  |  |
| `target` | string | yes |  |  |

### POST /api/owner/logs/ip-names/delete

Take a name off an address or a range

|  |  |
|---|---|
| Who may call | browser session only, instance admins and the owner |
| Errors | 400, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `target` | string | yes | e.g. `10.0.0.0/24` | An address, or a range such as 10.0.0.0/24. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `deleted` | boolean | yes |  |  |

### POST /api/owner/logs/prune

Apply the retention rules now

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`PruneResult`](#pruneresult).

### GET /api/owner/logs/stream

New log entries as they happen

|  |  |
|---|---|
| Who may call | browser session only, instance admins and the owner |
| Errors | 400, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `q` | query | string | no |  | The Logs screen's search. |

**Reply 200**: Success

Text, as `text/event-stream`.

### GET /api/owner/portal

ProjectPortal's accounts

The service accounts ProjectPortal works through, each with its live keys and when they expire.

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 404, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `accounts` | array of [`PortalAccount`](#portalaccount) | yes |  | Every service account, oldest first. |

### POST /api/owner/portal/connect

Connect ProjectPortal

Makes the service account named name (ProjectPortal when left out) if there is none, and one admin key for it, lasting days (1-365), that may make keys for other accounts and never makes sign-in links for other admins. owner_sign_in true also lets it sign you, the owner, in. Answers with the key and its credential, shown only now: paste it into ProjectPortal as this app's admin key.

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `days` | integer | yes | 1 to 365 | How long the key lasts, in days. |
| `name` | string | no | 1 to 80 characters; default `ProjectPortal` | The service account's name. Left out: ProjectPortal. |
| `owner_sign_in` | boolean or null | no |  | true lets the account sign you, the owner, in (owner_sign_in); false stops it. Left out: unchanged. |

**Reply 201**: Success

[`NewAPIKey`](#newapikey).

### POST /api/owner/portal/disconnect

Disconnect ProjectPortal

Revokes every key of the service account user_id, and with them every key and link those keys made. The account stays, with no way in, until Connect gives it a key again.

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `user_id` | integer | yes |  | The service account. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |
| `revoked` | integer | yes |  | Its keys revoked. The keys and links they made went with them. |

### POST /api/owner/portal/owner-sign-in

Let ProjectPortal sign you in

on true lets the service account user_id make one-time, 15-minute login links for you, the owner, so Join and Open in ProjectPortal sign you in as yourself. on false stops it. Links it already made still work until used or expired; Disconnect voids them.

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `on` | boolean | yes |  | true lets it make one-time login links for you; false stops it. |
| `user_id` | integer | yes | at least 1 | The service account. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### GET /api/owner/settings

config.yaml, as a form

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 404, 429, 503 |

**Reply 200**: Success

[`SettingsSnapshot`](#settingssnapshot).

### POST /api/owner/settings

Save settings

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `changes` | object | yes |  | Setting paths and their new values. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `version` | string | yes |  |  |

**Reply 200**: Success

[`SettingsResult`](#settingsresult).

### POST /api/portal/owner-login-link

A login link for the owner, for ProjectPortal

Only a service account's key, and only once the owner switched on "Sign me in from ProjectPortal" for that account (403 otherwise). Answers a login link for the owner that works once, for 15 minutes, and user_id, the owner's id here. Two-factor sign-in still asks for a code.

|  |  |
|---|---|
| Who may call | API key only, admins |
| MCP tool | None, HTTP only: ProjectPortal's own call: a way in as the owner is never an agent's tool. |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `expires_at` | string (date-time) or null | yes |  | null when it never expires. |
| `expires_in_seconds` | integer | yes |  | 0 when it never expires. |
| `login_path` | string | yes |  | Path of the login link. A credential: treat it like a password. |
| `max_uses` | integer | yes |  | 0 when unlimited. |
| `unlimited` | boolean | yes |  |  |
| `user_id` | integer | yes |  | The owner's account id here. |

## Monitoring

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/api.json`](#get-apiapijson) | This document | browser session or API key, anyone signed in |
| GET | [`/api/api.md`](#get-apiapimd) | The API reference as Markdown tables for people | browser session or API key, anyone signed in |
| GET | [`/api/health`](#get-apihealth) | Is the process up | anyone |
| GET | [`/api/mcp.json`](#get-apimcpjson) | The MCP tools: every tool /mcp has, its arguments, and the route it stands for | browser session or API key, anyone signed in |
| GET | [`/api/mcp.md`](#get-apimcpmd) | The MCP tools as Markdown tables for people | browser session or API key, anyone signed in |
| GET | [`/api/ready`](#get-apiready) | Can the server do real work | anyone |
| GET | [`/mcp`](#get-mcp) | Refused: this server has no stream | anyone |
| POST | [`/mcp`](#post-mcp) | Model Context Protocol, at the key's role | API key only, anyone signed in |
| DELETE | [`/mcp`](#delete-mcp) | Refused: this server keeps no sessions | anyone |

### GET /api/api.json

This document

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: The API reference itself; GET /api/mcp.json is the MCP one. |
| Errors | 401, 404, 429, 503 |

**Reply 200**: Success

An empty object.

### GET /api/api.md

The API reference as Markdown tables for people

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: The API reference itself, for people; GET /api/api.json is the same as JSON. |
| Errors | 401, 404, 429, 503 |

**Reply 200**: Success

Text, as `text/markdown`.

### GET /api/health

Is the process up

|  |  |
|---|---|
| Who may call | anyone |
| Errors | 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### GET /api/mcp.json

The MCP tools: every tool /mcp has, its arguments, and the route it stands for

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: The MCP reference itself; tools/list gives the same list. |
| Errors | 401, 404, 429, 503 |

**Reply 200**: Success

An empty object.

### GET /api/mcp.md

The MCP tools as Markdown tables for people

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: The MCP reference itself, for people; tools/list gives the same list. |
| Errors | 401, 404, 429, 503 |

**Reply 200**: Success

Text, as `text/markdown`.

### GET /api/ready

Can the server do real work

|  |  |
|---|---|
| Who may call | anyone |
| Errors | 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### GET /mcp

Refused: this server has no stream

|  |  |
|---|---|
| Who may call | anyone |
| Errors | 404, 429, 503 |

**Reply 405**: Success

### POST /mcp

Model Context Protocol, at the key's role

|  |  |
|---|---|
| Who may call | API key only, anyone signed in |
| MCP tool | None, HTTP only: The MCP endpoint itself. |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

An empty object.

**Reply 200**: Success

An empty object.

### DELETE /mcp

Refused: this server keeps no sessions

|  |  |
|---|---|
| Who may call | anyone |
| Errors | 404, 429, 503 |

**Reply 405**: Success

## Code and datasets

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/code`](#get-apicode) | Every paper that ships code | browser session or API key, anyone signed in |
| GET | [`/api/datasets`](#get-apidatasets) | What public data the library stands on | browser session or API key, anyone signed in |
| POST | [`/api/export/xlsx`](#post-apiexportxlsx) | A table as an Excel workbook | browser session or API key, anyone signed in |

### GET /api/code

Every paper that ships code

One row per paper whose text links a code host, with each repository as GitHub or OSF describe it, the methods its README confirms or its citing papers suggest, and where the paper is curated.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`list_code`](mcp.md#list_code) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `enrich` | map of boolean | yes |  | github, osf: whether a token is set (without one that host is not asked). |
| `papers` | array of object | yes |  | One per paper that links code: key, title, year, doi, journal, added, cites (OpenAlex), mods, lists (slug, name, position), tiers (slug, name, tier, color), figs (figures picked), and code: url, host, where, repo, info (GitHub or OSF: status, description, stars, language, methods), inferred (methods of the papers linking it), repaired (url, tier, confidence, original) for a link the PDF text mangled. |

### GET /api/datasets

What public data the library stands on

One row per paper that links a data archive record or names a public collection (HCP, NSD, ...), each record with what its archive says it is. The Datasets screen also groups these by dataset.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`list_datasets`](mcp.md#list_datasets) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `papers` | array of object | yes |  | One per paper that links data or names a public collection: key, title, year, doi, added, cites, mods, lists, tiers, figs, code_n, data (url, host, where, accession when recovered from a bare ds number, target, info: status, title, description), names (name, url, description). |

### POST /api/export/xlsx

A table as an Excel workbook

Turns the tables a screen is showing into one .xlsx: a sheet each, the header frozen and bold, links clickable. The screens send exactly the rows they show, in their order.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A file to download, made from the rows sent. |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `filename` | string | no | default `export` | The download's name, without .xlsx. |
| `sheets` | array of object | yes |  | The sheets, in order. At most 8. |
| `sheets[].columns` | array of string | yes |  | The header row. |
| `sheets[].name` | string | yes |  | The sheet's tab name (31 characters at most; cut to fit). |
| `sheets[].rows` | array of array of any | yes |  | The rows: text, numbers, or null. A cell that is an http(s) URL becomes a link. |

**Reply 200**: Success

Text, as `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`.

## Content

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/content/papers`](#get-apicontentpapers) | The papers a stage has not finished | browser session or API key, anyone signed in |
| GET | [`/api/content/status`](#get-apicontentstatus) | How far the content queue has got | browser session or API key, anyone signed in |
| GET | [`/api/paper/content`](#get-apipapercontent) | What is known about a paper | browser session or API key, anyone signed in |
| GET | [`/api/paper/text`](#get-apipapertext) | A paper's text as Markdown | browser session or API key, anyone signed in |
| POST | [`/api/papers/badges`](#post-apipapersbadges) | What is ready, for many papers | browser session or API key, anyone signed in |
| POST | [`/api/papers/retry`](#post-apipapersretry) | Try a failed stage again | browser session or API key, anyone signed in |

### GET /api/content/papers

The papers a stage has not finished

A stage's papers in some states, a page at a time: the ones still to do, or the failures with why, when they first and last failed, and how many tries -- the Status and Errors screens.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`content_papers`](mcp.md#content_papers) |
| Errors | 400, 401, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `stage` | query | string | no | one of `openalex`, `methods`, `code`, `datasets`, `modalities`, `figures`, `ocr`; default `openalex` | The stage. |
| `state` | query | string | no | one of `unfinished`, `failed`, `not_found`, `errors`, `pending`, `done`; default `unfinished` | "unfinished" (default): pending, running and failed. "errors": failed and not found. |
| `q` | query | string | no |  | Only papers whose title, DOI or error contains this. |
| `sort` | query | string | no | one of `added`, `title`, `year`, `journal`, `state`, `error`, `attempts`, `first_failed`, `last_failed`; default `added` | Default added (newest first). |
| `dir` | query | string | no | one of `asc`, `desc`; default `desc` | Default desc. |
| `limit` | query | integer | no | 1 to 1000; default `100` | Rows to return. Default 100. |
| `offset` | query | integer | no | at least 0 | Rows to skip: the next value of the previous page. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `next` | integer or null | yes |  | Offset of the next page, or null on the last one. |
| `papers` | array of object | yes |  | key, title, doi, year, state, attempts, error, first_failed, last_failed, next_at. |
| `total` | integer | yes |  |  |

### GET /api/content/status

How far the content queue has got

Per stage, how many papers are done, pending, running, failed or not found; the missing pool's size; what is running.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`content_status`](mcp.md#content_status) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `library` | object | yes |  | papers, with_text, no_pdf, no_pdf_doi (those of no_pdf that have a DOI), text_pending. |
| `openalex_enabled` | boolean | yes |  |  |
| `openalex_key` | boolean | yes |  | Whether library.openalex_api_key is set. |
| `pool` | map of integer | yes |  | The missing pool: all, refs, citing, and papers (library papers whose network is in). |
| `running` | map of string | yes |  | The paper each lane (net, local) is working on now. |
| `stages` | map of map of integer | yes |  | Per stage, how many papers are in each state. |
| `workers` | array of object | yes |  | The heavy-stage workers (`python -m app worker`) that checked in lately: id, host, pid, started, beat, doing (the task in hand), stages, alive (checked in within 90 s). |

### GET /api/paper/content

What is known about a paper

Everything derived about one paper so far: its sections (the methods split), code and dataset links, modality tags, its OpenAlex network, and the state of each stage. Asking moves its unfinished stages to the front of the queue, so what someone is looking at is done first.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`get_paper_content`](mcp.md#get_paper_content) |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key` | query | string | no |  | The paper's key, from search_library. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `content` | object | yes |  | stages: each stage's state (pending, running, done, failed, not_found, none) with its error and summary; sections (the text split on its headings), code, data and names (links and datasets found), modalities, network (OpenAlex id, reference and citer counts, how many of each are in the library) and openalex_abstract. |
| `key` | string | yes |  |  |
| `lists` | array of object | yes |  | The lists the paper is on: slug, name, position. |

### GET /api/paper/text

A paper's text as Markdown

The paper's text as the methods stage split it, as Markdown (a heading per section), to read in the browser: the whole text (part=md) or only its methods (part=methods). format=html returns the same text as a web page to read (a contents list and a heading per section) instead of Markdown. 404 until that stage has read it.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: Plain text, for a browser to show (HTML with format=html). |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key` | query | string | no |  | The paper's key, from search_library. |
| `part` | query | string | no | one of `md`, `methods`; default `md` | md (default): the whole text, a heading per section. methods: its methods sections only. |
| `format` | query | string | no | one of `md`, `html`; default `md` | md (default): Markdown as plain text. html: a reading view for a browser, with a contents list. |

**Reply 200**: Success

Text, as `text/plain`.

### POST /api/papers/badges

What is ready, for many papers

A short summary of each paper's content, for the badges on every row that shows a paper. A paper with nothing worked out yet is left out; 404 when none of the papers sent has any.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`content_badges`](mcp.md#content_badges) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `keys` | array of string | yes |  | Paper keys. At most 5000. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `badges` | map of object | yes |  | Per key: states (each stage's state), code and data (how many links), methods (a methods section was found), mods, refs and citers, errors. |

### POST /api/papers/retry

Try a failed stage again

Put failed (and not-found) stages back in the queue at once: one paper's, one stage's across the library, or one paper's one stage. A not-found OpenAlex lookup is only ever asked again this way.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`retry_content`](mcp.md#retry_content) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `key` | string | no |  | A paper's key. Empty: every paper. |
| `stage` | string | no |  | One stage. Empty: every stage. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `queued` | integer | yes |  | How many stages were put back in the queue. |

## Crawl

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/crawl`](#get-apicrawl) | The crawl's progress and past runs | browser session or API key, anyone signed in |
| POST | [`/api/crawl`](#post-apicrawl) | Start a crawl | browser session or API key, anyone signed in |
| POST | [`/api/crawl/stop`](#post-apicrawlstop) | Stop the crawl | browser session or API key, anyone signed in |
| GET | [`/api/crawl/{search}`](#get-apicrawlsearch) | A saved search's last crawl | browser session or API key, anyone signed in |
| GET | [`/api/crawl/{search}/export.xlsx`](#get-apicrawlsearchexportxlsx) | A crawl as a workbook | browser session or API key, anyone signed in |

### GET /api/crawl

The crawl's progress and past runs

Whether a crawl is running and how far it has got, and the last crawl of each saved search.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`crawl_status`](mcp.md#crawl_status) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

[`CrawlStatus`](#crawlstatus).

### POST /api/crawl

Start a crawl

A best-first walk over OpenAlex from the library papers matching a saved search: score = keyword_weight x terms matched + cite_weight x log10(citations + 1) + link_weight x times reached. Runs in the background; GET /api/crawl says how far it has got, and the result replaces that search's last one.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`start_crawl`](mcp.md#start_crawl) |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `api_budget` | integer | no | 0 to 20000; default `1000` | OpenAlex requests at most; 0 uses only what is cached. |
| `cite_weight` | number | no | 0 to 10; default `0.4` |  |
| `cited_by` | boolean | no | default `true` | Also walk forward, to the works citing each one. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `keyword_weight` | number | no | 0 to 10; default `1` |  |
| `link_weight` | number | no | 0 to 10; default `0.5` |  |
| `max_depth` | integer | no | 0 to 4; default `2` |  |
| `max_visits` | integer | no | 1 to 5000; default `500` |  |
| `min_novel_hits` | integer | no | 0 to 50; default `2` | Terms a work needs to be reported. |
| `min_seed_hits` | integer | no | 0 to 50; default `1` | Terms a library paper needs to be a seed. |
| `search` | string | yes | at least 1 characters | The saved search whose terms score the works (id or name). |

**Reply 202**: Success

[`CrawlStatus`](#crawlstatus).

### POST /api/crawl/stop

Stop the crawl

Stop the crawl under way; what it found so far is kept as its result.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`stop_crawl`](mcp.md#stop_crawl) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`CrawlStatus`](#crawlstatus).

### GET /api/crawl/{search}

A saved search's last crawl

The works the last crawl for a saved search found, best score first.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`get_crawl`](mcp.md#get_crawl) |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `search` | path | string | yes | 1 to 120 characters | The search's id, or its name. |
| `view` | query | string | no | one of `novel`, `visited`; default `novel` | "novel" (default): works you lack. "visited": every work walked. |
| `limit` | query | integer | no | 1 to 2000; default `500` |  |

**Reply 200**: Success

[`CrawlResult`](#crawlresult).

### GET /api/crawl/{search}/export.xlsx

A crawl as a workbook

The last crawl for a saved search: Novel and Visited sheets, with score, terms matched, links, depth and where each was reached from.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A file to download. |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `search` | path | string | yes | 1 to 120 characters | The search's id, or its name. |

**Reply 200**: Success

Text, as `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`.

## Figures

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/figures`](#get-apifigures) | Papers and their figures | browser session or API key, anyone signed in |
| GET | [`/api/figures/export`](#get-apifiguresexport) | A view's picks as a file | browser session or API key, anyone signed in |
| GET | [`/api/figures/image`](#get-apifiguresimage) | One figure's image | browser session or API key, anyone signed in |
| POST | [`/api/figures/pick`](#post-apifigurespick) | Pick or unpick figures | browser session or API key, anyone signed in |
| POST | [`/api/figures/replace`](#post-apifiguresreplace) | Replace a view's picks | browser session or API key, anyone signed in |
| POST | [`/api/figures/skip`](#post-apifiguresskip) | Skip or unskip papers | browser session or API key, anyone signed in |
| GET | [`/api/figures/state`](#get-apifiguresstate) | A view's picks and skipped papers | browser session or API key, anyone signed in |

### GET /api/figures

Papers and their figures

The papers whose figures have been cropped, with their figures, a page of papers at a time: every figure, or the method figures (captions matching config/method-images.txt). Each figure says whether it is picked in this view and in the other; chips, modality and keyword filters narrow the papers.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`list_figures`](mcp.md#list_figures) |
| Errors | 400, 401, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `view` | query | string | no | one of `all`, `method`; default `all` | "all" (default): every figure. "method": the figures whose caption reads as a model design. |
| `sort` | query | string | no | one of `added`, `published`, `match`, `count`, `title`; default `added` | added (default: when it reached Zotero), published, match (best caption match), count (most figures), title. |
| `dir` | query | string | no | one of `asc`, `desc`; default `desc` | Default desc. |
| `chip` | query | string | no | one of `all`, `lead`, `selected`, `skipped`, `other`; default `all` | all (default: every paper not skipped), lead (a structural term opens a caption), selected (a figure is picked), skipped, other (a figure is picked in the other view). |
| `mod` | query | string | no |  | Only papers tagged with this modality. |
| `term` | query | string | no |  | Only papers with a caption matching this keyword (method view). |
| `q` | query | string | no |  | Only papers whose title, DOI or a caption contains this. |
| `limit` | query | integer | no | 1 to 200; default `40` | Papers to return. Default 40. |
| `offset` | query | integer | no | at least 0 | Papers to skip: the next value of the previous page. |
| `at` | query | string | no |  | A paper's key: the reply's at says where it sits in this order. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `at` | integer or null | yes |  | Where the paper named by at sits among the matching papers (null: not among them). |
| `counts` | map of integer | yes |  | Papers under each chip: all, lead, selected, skipped, other. |
| `figures` | integer | yes |  | How many figures the matching papers show. |
| `mods` | array of object | yes |  | The modalities of the papers shown, with counts. |
| `next` | integer or null | yes |  | Offset of the next page, or null on the last one. |
| `papers` | array of object | yes |  | key, title, year, doi, added, date, skipped, mods, terms, lead, best, and figures: n, id (<key>#figure-N), page, caption, w, h, dup, picked, picked_other, match (score, terms, strong, lead, spans). |
| `picks` | integer | yes |  | Figures picked in this view. |
| `skips` | integer | yes |  | Papers skipped in this view. |
| `terms` | array of object | yes |  | The caption keywords matched, with counts (method view). |
| `total` | integer | yes |  |  |
| `workers` | boolean | yes |  | Whether a figures worker is running now. |

### GET /api/figures/export

A view's picks as a file

Every picked figure of a view, in pick order, with its paper, DOI and caption: a JSON or CSV file to download.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A file to download; figure_picks gives the ids as data. |
| Errors | 400, 401, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `view` | query | string | no | one of `all`, `method`; default `all` | "all" (default): every figure. "method": the figures whose caption reads as a model design. |
| `format` | query | string | no | one of `json`, `csv`; default `json` | json (default) or csv. |

**Reply 200**: Success

Raw bytes, as `application/octet-stream`.

### GET /api/figures/image

One figure's image

A figure crop: a small copy for the grid (WebP; the full PNG until that copy is made), or the full crop (PNG). n=0 is the paper's montage.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: An image, for a browser to show. |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key` | query | string | no |  | The paper's key. |
| `n` | query | integer | no | at least 0 | The figure's number; 0 is the paper's montage. |
| `size` | query | string | no | one of `thumb`, `full`; default `thumb` | thumb (default, 512 px wide) or full (the 400 DPI crop). |

**Reply 200**: Success

Text, as `image/webp`.

### POST /api/figures/pick

Pick or unpick figures

Pick figures in one view (a new pick goes last), or take picks back.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`pick_figures`](mcp.md#pick_figures) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `ids` | array of string | yes |  | Figure ids, "<paper key>#figure-N". At most 1000. |
| `pick` | boolean | no | default `true` | true picks them (default), false unpicks them. |
| `view` | string | yes | one of `all`, `method` | "all" or "method": each view has its own picks. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `selected` | array of string | yes |  | The picked figures' ids, in pick order. |
| `skipped` | array of string | yes |  | The skipped papers' keys. |

### POST /api/figures/replace

Replace a view's picks

Set a view's picks and skipped papers outright: Clear sends both empty, and its undo sends the old ones back. Papers this library does not have (and that are not skipped now) are left out; 404 when that is all of them.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`set_figure_picks`](mcp.md#set_figure_picks) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `selected` | array of string | no |  | The picks to keep, in order. |
| `skipped` | array of string | no |  | The skipped papers to keep. |
| `view` | string | yes | one of `all`, `method` | "all" or "method": each view has its own picks. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `selected` | array of string | yes |  | The picked figures' ids, in pick order. |
| `skipped` | array of string | yes |  | The skipped papers' keys. |

### POST /api/figures/skip

Skip or unskip papers

Hide papers you are done with from one view, or bring them back. Keys of papers this library does not have (and that are not skipped now) are ignored; 404 when that is all of them.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`skip_figure_papers`](mcp.md#skip_figure_papers) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `keys` | array of string | yes |  | Paper keys. At most 1000. |
| `skip` | boolean | no | default `true` | true skips them (default), false brings them back. |
| `view` | string | yes | one of `all`, `method` | "all" or "method": each view has its own picks. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `selected` | array of string | yes |  | The picked figures' ids, in pick order. |
| `skipped` | array of string | yes |  | The skipped papers' keys. |

### GET /api/figures/state

A view's picks and skipped papers

Every picked figure (in pick order) and every skipped paper of one view.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`figure_picks`](mcp.md#figure_picks) |
| Errors | 400, 401, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `view` | query | string | no | one of `all`, `method`; default `all` | "all" (default): every figure. "method": the figures whose caption reads as a model design. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `selected` | array of string | yes |  | The picked figures' ids, in pick order. |
| `skipped` | array of string | yes |  | The skipped papers' keys. |

## Find papers

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/find`](#get-apifind) | Search the paper sites | browser session or API key, anyone signed in |

### GET /api/find

Search the paper sites

Search OpenAlex, arXiv, PubMed, Crossref or OpenReview for papers, newest first (crossref and openreview: best match first), and say which are already in the library. The server asks the site, so the caller needs no access to it. Nothing is saved. Searches of one site wait for each other, with the pause that site asks for.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`find_papers`](mcp.md#find_papers) |
| Errors | 400, 401, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `source` | query | string | no | one of `openalex`, `arxiv`, `pubmed`, `crossref`, `openreview`; default `openalex` | The site to search. Default openalex. |
| `q` | query | string | no | at most 4000 characters | The search, in that site's own syntax. openalex: AND, OR, NOT, parentheses and "phrases", over title and abstract. arxiv: abs:fMRI AND (abs:transformer OR ti:mamba). pubmed: fMRI[Title/Abstract] AND .... crossref: plain words, or one DOI to get its record. openreview: plain words. |
| `since` | query | string | no |  | Only papers from this day on, such as 2026-12-01: published (openalex, crossref), submitted (arxiv, openreview) or entered (pubmed). |
| `until` | query | string | no |  | Only papers up to this day. |
| `cites` | query | string | no |  | openalex only: works citing any of these, as OpenAlex ids, comma-separated (at most 50). |
| `publisher` | query | string | no |  | openalex only: one publisher and its imprints, as an OpenAlex id (P4310319965 is Springer Nature). |
| `new_only` | query | boolean | no |  | Leave out papers already in the library. total still counts them. |
| `abstracts` | query | boolean | no | default `true` | Include abstracts. Default true. |
| `page` | query | integer | no | 1 to 1000; default `1` |  |
| `limit` | query | integer | no | 1 to 100; default `50` | Papers a page. Default 50. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `error` | string | yes |  | Why the site could not be searched; empty when it was. works is then empty, which does not mean nothing matches. |
| `next` | integer or null | yes |  | The next page, or null on the last one. |
| `total` | integer | yes |  | How many the site says match. openreview counts before the dates are applied. |
| `works` | array of object | yes |  | source, id (the site's own), title, doi, year, date, journal, authors, abstract, url, type, and in_library (by DOI or by title). |

## Google Sheets

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/lists/{slug}/sheet`](#get-apilistsslugsheet) | A list's Google Sheet mirror | browser session or API key, anyone signed in |
| POST | [`/api/lists/{slug}/sheet`](#post-apilistsslugsheet) | Mirror a list to a Google Sheet | browser session or API key, anyone signed in |

### GET /api/lists/{slug}/sheet

A list's Google Sheet mirror

Whether the list is mirrored to a Google Sheet, how, and how the last push and read-back went.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`get_list_sheet`](mcp.md#get_list_sheet) |
| Errors | 400, 401, 404, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes | 1 to 200 characters | The list's slug. |

**Reply 200**: Success

[`SheetMirror`](#sheetmirror).

### POST /api/lists/{slug}/sheet

Mirror a list to a Google Sheet

Switch a list's Google Sheet mirror off, one-way or two-way; sync now; or overwrite the sheet with the list.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`set_list_sheet`](mcp.md#set_list_sheet) |
| Errors | 400, 401, 403, 404, 409, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes | 1 to 200 characters | The list's slug. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `mode` | string or null | no | one of `off`, `one-way`, `two-way` | off; one-way (the list is pushed to its sheet after each change); two-way (also read back every poll_seconds). The first switch on makes the spreadsheet. |
| `overwrite` | boolean | no |  | Write the list over the sheet now, dropping anything typed there since the last read. |
| `sync_now` | boolean | no |  | Push (and read back, two-way) now. |

**Reply 200**: Success

[`SheetMirror`](#sheetmirror).

## Import

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/import`](#get-apiimport) | How your import is going | browser session or API key, anyone signed in |
| POST | [`/api/import/cancel`](#post-apiimportcancel) | Stop your import | browser session or API key, anyone signed in |
| POST | [`/api/import/clear`](#post-apiimportclear) | Clear your import's rows | browser session or API key, anyone signed in |
| POST | [`/api/import/pdf`](#post-apiimportpdf) | Send a PDF to import | browser session or API key, anyone signed in |
| POST | [`/api/import/retry`](#post-apiimportretry) | Retry the URLs that did not make it | browser session or API key, anyone signed in |
| POST | [`/api/import/urls`](#post-apiimporturls) | Import papers by URL or DOI | browser session or API key, anyone signed in |

### GET /api/import

How your import is going

Your import's rows, newest last: each URL or PDF, what it turned out to be, and whether it was added.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`import_status`](mcp.md#import_status) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

[`ImportStatus`](#importstatus).

### POST /api/import/cancel

Stop your import

Stops after the row under way; the rows still waiting are marked cancelled. What was added stays.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`cancel_import`](mcp.md#cancel_import) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`ImportStatus`](#importstatus).

### POST /api/import/clear

Clear your import's rows

Forgets a finished import's rows. The papers it added stay in your library.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: The page's tidy-up; GET /api/import shows the rows until a day after the job ends anyway. |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`ImportStatus`](#importstatus).

### POST /api/import/pdf

Send a PDF to import

One piece of a PDF, starting at offset: chunk_bytes long (GET /api/import), but the last. When the last arrives the PDF is read for its DOI or title, looked up, and added to your library with the file.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: For the Import screen's file drop; an agent has no file to send. |
| Errors | 400, 401, 403, 409, 413, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `upload` | query | string | no |  | Your own id for this file, 16 to 32 hex digits, the same for each of its pieces. |
| `filename` | query | string | no | at most 255 characters | The file's name. |
| `size` | query | integer | no | at least 1; default `1` | The whole file's size in bytes. |
| `offset` | query | integer | no | at least 0 | Where this piece starts: a multiple of chunk_bytes. 0 starts the file over. |
| `lists` | query | string | no | at most 4000 characters | Lists each paper also joins, by slug, once it is in your library (or found already there). Empty: the library only. Comma-separated; read with the last piece. |
| `X-CSRF-Token` | header | string | no |  | From GET /api/me. Browser sessions only. |

**Request body**

Raw bytes, as `application/octet-stream`.

**Reply 200**: Success

[`ImportPdfReply`](#importpdfreply).

### POST /api/import/retry

Retry the URLs that did not make it

Sends again the URLs whose rows ended as login (behind the proxy's sign-in) or failed. Papers waiting for a proxy sign-in are sent by themselves once you sign in; this does it now, those from before a restart too.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`retry_import`](mcp.md#retry_import) |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `states` | array of string | no |  | Which rows to send again: "login", "failed" or "metadata". Empty: login and failed. |

**Reply 202**: Success

[`ImportStatus`](#importstatus).

### POST /api/import/urls

Import papers by URL or DOI

Adds each paper a URL, DOI or arXiv id names to your library, with its PDF where one can be had: arXiv, an open-access copy, or the publisher through your library proxy when you have set one. A paper you already have is left alone, or given its PDF when it has none. One behind your proxy's sign-in is saved without its PDF, which is fetched by itself once you sign in again (proxy_status says whether you are). Pass lists to put each paper on those lists too, including papers already in your library (one already on a list is skipped). At most 200 at once. Runs in the background: GET /api/import says how it goes.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`import_papers`](mcp.md#import_papers) |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `lists` | array of string | no |  | Lists each paper also joins, by slug, once it is in your library (or found already there). Empty: the library only. |
| `text` | string | no | at most 400000 characters | URLs, DOIs or arXiv ids, one a line (or separated by spaces). |
| `urls` | array of string | no |  | The same, as a list. |

**Reply 202**: Success

[`ImportStatus`](#importstatus).

## Ingest

| Method | Path | Summary | Who may call |
|---|---|---|---|
| POST | [`/api/ingest/file`](#post-apiingestfile) | Send a piece of an attachment's file | browser session or API key, anyone signed in |
| POST | [`/api/ingest/items`](#post-apiingestitems) | Add papers to your library | browser session or API key, anyone signed in |
| GET | [`/api/ingest/target`](#get-apiingesttarget) | Where papers you send go | browser session or API key, anyone signed in |

### POST /api/ingest/file

Send a piece of an attachment's file

The body is one piece of the file, starting at offset: chunk_bytes long, but the last, which ends the file. Send the pieces in order. When the last arrives the library stores the file as Zotero's WebDAV sync does, and the attachment opens in PRMA.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: For the Zotero plugin, which sends a paper's Zotero JSON and files; an agent has neither. |
| Errors | 400, 401, 403, 404, 409, 413, 424, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key` | query | string | no |  | The attachment item's Zotero key, stored first with POST /api/ingest/items. |
| `filename` | query | string | no | at most 255 characters | The file's name, without folders. |
| `size` | query | integer | no | at least 1; default `1` | The whole file's size in bytes. |
| `offset` | query | integer | no | at least 0 | Where this piece starts: a multiple of chunk_bytes (GET /api/ingest/target). 0 starts the file over. |
| `mtime` | query | integer | no | at least 0 | The file's modification time, in milliseconds since 1970. Default: now. |
| `scratch` | query | string | no | at most 200 characters | The scratch list the attachment's item was sent to, if it was. |
| `X-CSRF-Token` | header | string | no |  | From GET /api/me. Browser sessions only. |

**Request body**

Raw bytes, as `application/octet-stream`.

**Reply 200**: Success

[`IngestFileReply`](#ingestfilereply).

### POST /api/ingest/items

Add papers to your library

Stores items and collections, as Zotero's JSON and with their Zotero keys, in the library GET /api/ingest/target names (or, with scratch, on the scratch pad). Collections go first, then each item after its parent. Sending the same again changes nothing. A paper the library already has (the same DOI, or the same title once a site's name is cut off it) is not stored again: its attachments and notes, sent now or later, go under the paper already there, and a web page saved earlier for the paper is merged into it. At most 200 items and 200 collections. Then send each attachment's file to POST /api/ingest/file. The paper shows up in the library seconds later.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: For the Zotero plugin, which sends a paper's Zotero JSON and files; an agent has neither. |
| Errors | 400, 401, 403, 409, 424, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `collections` | array of object | no |  | Each {key, data}: Zotero's JSON for a collection the items are filed in, and its parents. Optional. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `items` | array of object | no |  | Each {key, data}: data is Zotero's JSON for the item (Zotero.Item.toJSON(), the web API's data object), key its 8-character Zotero key. The paper, then its attachments and notes (parentItem names the paper). |
| `scratch` | string | no | at most 200 characters | A scratch list's slug: the items go to the copies of its papers on the scratch pad, not to your library. Every paper sent must be on that list already (409 otherwise); collections are ignored. |

**Reply 200**: Success

[`IngestItemsReply`](#ingestitemsreply).

### GET /api/ingest/target

Where papers you send go

Your own library if you connected one on the Account screen, else the server's library (admins only, and only when it is a ZoteroWebDAV server). Never names the library's address. The Zotero plugin's Test connection button asks this.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: For the Zotero plugin, which sends a paper's Zotero JSON and files; an agent has neither. |
| Errors | 401, 429, 503 |

**Reply 200**: Success

[`IngestTarget`](#ingesttarget).

## Instances

| Method | Path | Summary | Who may call |
|---|---|---|---|
| POST | [`/api/owner/control`](#post-apiownercontrol) | Go back to the Instances screen | browser session only, the owner |
| GET | [`/api/owner/instances`](#get-apiownerinstances) | Every instance | browser session or API key, admins |
| POST | [`/api/owner/instances`](#post-apiownerinstances) | Create an instance | browser session or API key, admins |
| POST | [`/api/owner/instances/legacy-credentials/end`](#post-apiownerinstanceslegacy-credentialsend) | Stop credentials from before instances working | browser session only, the owner |
| GET | [`/api/owner/instances/{iid}/accounts`](#get-apiownerinstancesiidaccounts) | An instance's accounts | browser session only, the owner |
| POST | [`/api/owner/instances/{iid}/admins`](#post-apiownerinstancesiidadmins) | Appoint or remove an instance admin | browser session or API key, admins |
| POST | [`/api/owner/instances/{iid}/archive`](#post-apiownerinstancesiidarchive) | Archive an instance | browser session only, the owner |
| POST | [`/api/owner/instances/{iid}/auth-overrides`](#post-apiownerinstancesiidauth-overrides) | Tighten sign-in for one instance | browser session only, the owner |
| POST | [`/api/owner/instances/{iid}/enter`](#post-apiownerinstancesiidenter) | Go into an instance as its owner | browser session only, the owner |
| POST | [`/api/owner/instances/{iid}/export`](#post-apiownerinstancesiidexport) | Download one instance | browser session only, the owner |
| POST | [`/api/owner/instances/{iid}/limits`](#post-apiownerinstancesiidlimits) | Set an instance's limits | browser session only, the owner |
| POST | [`/api/owner/instances/{iid}/rename`](#post-apiownerinstancesiidrename) | Rename an instance | browser session or API key, admins |
| POST | [`/api/owner/instances/{iid}/restore`](#post-apiownerinstancesiidrestore) | Bring an archived instance back | browser session only, the owner |
| POST | [`/api/owner/instances/{iid}/users/{user_id}/move`](#post-apiownerinstancesiidusersuser_idmove) | Move an account to another instance | browser session or API key, admins |
| GET | [`/api/owner/storage`](#get-apiownerstorage) | The disk, and each instance's share | browser session only, the owner |

### POST /api/owner/control

Go back to the Instances screen

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `expires_at` | string (date-time) or null | yes |  | null when it never expires. |
| `expires_in_seconds` | integer | yes |  | 0 when it never expires. |
| `login_path` | string | yes |  | Path of the login link. A credential: treat it like a password. |
| `max_uses` | integer | yes |  | 0 when unlimited. |
| `unlimited` | boolean | yes |  |  |

### GET /api/owner/instances

Every instance

Every instance, for the owner's session in control, or a service account's admin key in control (ProjectPortal's).

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | None, HTTP only: For ProjectPortal's control key, which calls the HTTP API; an MCP connection works inside one instance. |
| Errors | 401, 403, 404, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `instances` | array of [`Instance`](#instance) | yes |  |  |
| `legacy_credentials` | boolean | yes |  | Links, keys and browsers from before instances still work in the instance they were moved into. |
| `legacy_instance` | string | no |  | The instance they work in. |
| `legacy_used_30d` | integer or null | no |  | How many of them were used in the last 30 days: sessions, keys and links, each counted once. Only while they still work. |

### POST /api/owner/instances

Create an instance

Makes an instance and its first instance admin, and answers that admin's one-use login link. For the owner's session in control, or a service account's admin key in control (ProjectPortal's); a key also gets portal_key, an admin key for a service account of the same name inside the new instance, lasting as long as the calling key.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | None, HTTP only: For ProjectPortal's control key, which calls the HTTP API; an MCP connection works inside one instance. |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `admin_name` | string | no | at most 80 characters | Name of its first instance admin. Defaults to Instance admin. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `name` | string | yes | 1 to 80 characters | The instance's name. Only the owner sees it. |

**Reply 201**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `admin_user_id` | integer | yes |  |  |
| `expires_at` | string (date-time) or null | yes |  | null when it never expires. |
| `expires_in_seconds` | integer | yes |  | 0 when it never expires. |
| `iid` | string | yes |  |  |
| `login_path` | string | yes |  | Path of the login link. A credential: treat it like a password. |
| `max_uses` | integer | yes |  | 0 when unlimited. |
| `portal_key` | [`NewAPIKey`](#newapikey) or null | no |  | Only when a control key made the instance: an admin key, shown only now, for a service account of the same name inside it. |
| `unlimited` | boolean | yes |  |  |

### POST /api/owner/instances/legacy-credentials/end

Stop credentials from before instances working

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### GET /api/owner/instances/{iid}/accounts

An instance's accounts

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `iid` | path | string | yes |  | The instance's id. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `users` | array of [`User`](#user) | yes |  |  |

### POST /api/owner/instances/{iid}/admins

Appoint or remove an instance admin

Makes an account of an instance its instance admin (on: true), or an admin again (on: false). For the owner's session in control, or a service account's admin key in control (ProjectPortal's).

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | None, HTTP only: For ProjectPortal's control key, which calls the HTTP API; an MCP connection works inside one instance. |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `iid` | path | string | yes |  | The instance's id. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `on` | boolean | yes |  | true makes the account an instance admin; false makes it an admin. |
| `user_id` | integer | yes | at least 1 |  |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/owner/instances/{iid}/archive

Archive an instance

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `iid` | path | string | yes |  | The instance's id. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/owner/instances/{iid}/auth-overrides

Tighten sign-in for one instance

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `iid` | path | string | yes |  | The instance's id. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `api_keys_off` | boolean | no |  |  |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `invite_links_off` | boolean | no |  |  |
| `passwords_off` | boolean | no |  |  |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/owner/instances/{iid}/enter

Go into an instance as its owner

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `iid` | path | string | yes |  | The instance's id. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `expires_at` | string (date-time) or null | yes |  | null when it never expires. |
| `expires_in_seconds` | integer | yes |  | 0 when it never expires. |
| `login_path` | string | yes |  | Path of the login link. A credential: treat it like a password. |
| `max_uses` | integer | yes |  | 0 when unlimited. |
| `unlimited` | boolean | yes |  |  |

### POST /api/owner/instances/{iid}/export

Download one instance

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `iid` | path | string | yes |  | The instance's id. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `include_key` | boolean | no |  | Put the instance's own key in the file, so it opens without this container. Never secret.key. |

**Reply 200**: Success

Text, as `application/gzip`.

### POST /api/owner/instances/{iid}/limits

Set an instance's limits

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `iid` | path | string | yes |  | The instance's id. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `max_accounts` | integer | yes | at least 0 | Accounts allowed. 0 uses the server's default. |
| `requests_per_minute` | integer | yes | at least 0 | Requests per minute. 0 uses the server's default. |
| `storage_bytes` | integer | yes | at least 0 | File bytes allowed. 0 uses the server's default. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/owner/instances/{iid}/rename

Rename an instance

Renames an instance. For the owner's session in control, or a service account's admin key in control (ProjectPortal's).

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | None, HTTP only: For ProjectPortal's control key, which calls the HTTP API; an MCP connection works inside one instance. |
| Errors | 400, 401, 403, 404, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `iid` | path | string | yes |  | The instance's id. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `name` | string | yes | 1 to 80 characters |  |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/owner/instances/{iid}/restore

Bring an archived instance back

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 400, 403, 404, 409, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `iid` | path | string | yes |  | The instance's id. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

### POST /api/owner/instances/{iid}/users/{user_id}/move

Move an account to another instance

Moves one account of instance iid, with everything it made, into instance to_iid of this container, in one step: the export and import of an account's data, inside the server, with no size cap. Records get new ids, names clash by on_name_clash, files are sealed again under the target's keys. Without into_user_id the move creates the receiving account; unless keep_source, the source account is deleted once the move has committed. 404 for an instance or account that is not there; 400 when to_iid is iid; 503 instance_offline, 410 instance_purged or 409 for an archived instance; 409 owner_seat for an owner seat, 409 for a service account, 409 instance_full past the target's max_accounts, 409 for a username the target already has; 413 instance_quota past its storage. For the owner's session in control, or a service account's admin key in control (ProjectPortal's).

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | None, HTTP only: For ProjectPortal's control key, which calls the HTTP API; an MCP connection works inside one instance. |
| Errors | 400, 401, 403, 404, 409, 410, 413, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `iid` | path | string | yes |  | The instance's id. |
| `user_id` | path | integer | yes | at least 1 | The account to move, in instance iid. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `dry_run` | boolean | no |  | true runs the whole move and keeps nothing: nothing is created, imported or deleted. |
| `into_user_id` | integer | no |  | An account of to_iid to merge into. Left out, the move creates one with the source's display name, role, expiry and username. |
| `keep_source` | boolean | no |  | true leaves the source account where it is; by default it is deleted once the move has committed. |
| `on_name_clash` | string | no |  | A record whose name the receiving account already has: suffix (the default), merge or skip, as the import's. |
| `to_iid` | string | yes |  | The instance it moves to, another of this container's. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `created` | boolean | yes |  | true when the move made the receiving account (or would have, on a dry run). |
| `dry_run` | boolean | yes |  |  |
| `not_transferred` | array of [`UserDataNotCopied`](#userdatanotcopied) | yes |  | The kinds of record that did not move, and why. |
| `parts` | array of [`TransferPart`](#transferpart) | yes |  | What each part imported, in the order the app registered them. |
| `source_deleted` | boolean | yes |  | false with keep_source, on a dry run, or when the delete after the move failed: then the account is in both instances until it is deleted. |
| `user_id` | integer | yes |  | The receiving account in to_iid; 0 on a dry run that would have created one. |

### GET /api/owner/storage

The disk, and each instance's share

|  |  |
|---|---|
| Who may call | browser session only, the owner |
| Errors | 404, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `disk_free_bytes` | integer | no |  | Left out where the system will not say. |
| `disk_total_bytes` | integer | no |  | Left out where the system will not say. |
| `instances` | array of object | yes |  |  |
| `instances[].bytes` | integer | yes |  | Everything in the instance's folder: database, files and log. |
| `instances[].iid` | string | yes |  |  |

## Library

| Method | Path | Summary | Who may call |
|---|---|---|---|
| POST | [`/api/exists`](#post-apiexists) | Which of these papers are in the library | browser session or API key, anyone signed in |
| GET | [`/api/library/export.bib`](#get-apilibraryexportbib) | Your library as BibTeX | browser session or API key, anyone signed in |
| GET | [`/api/library/export.json`](#get-apilibraryexportjson) | Your library as CSL JSON | browser session or API key, anyone signed in |
| GET | [`/api/library/export.ris`](#get-apilibraryexportris) | Your library as RIS | browser session or API key, anyone signed in |
| GET | [`/api/library/export.zip`](#get-apilibraryexportzip) | Your library for Zotero | browser session or API key, anyone signed in |
| GET | [`/api/library/import`](#get-apilibraryimport) | Your library import's progress | browser session or API key, anyone signed in |
| POST | [`/api/library/import/cancel`](#post-apilibraryimportcancel) | Stop or discard a library import | browser session or API key, anyone signed in |
| POST | [`/api/library/import/file`](#post-apilibraryimportfile) | Upload a piece of a Zotero or Mendeley export | browser session or API key, anyone signed in |
| POST | [`/api/library/import/run`](#post-apilibraryimportrun) | Check or import an uploaded Zotero or Mendeley export | browser session or API key, anyone signed in |
| GET | [`/api/library/links`](#get-apilibrarylinks) | What a paper's links need | browser session or API key, anyone signed in |
| POST | [`/api/library/merge`](#post-apilibrarymerge) | Merge papers saved twice | browser session or API key, anyone signed in |
| GET | [`/api/library/status`](#get-apilibrarystatus) | How the library is doing | browser session or API key, anyone signed in |
| GET | [`/api/library/stream`](#get-apilibrarystream) | When the library moves | browser session or API key, anyone signed in |
| GET | [`/api/library/transfer`](#get-apilibrarytransfer) | Moving your library to and from Zotero | browser session or API key, anyone signed in |
| GET | [`/api/library/trash`](#get-apilibrarytrash) | Papers in the trash | browser session or API key, anyone signed in |
| POST | [`/api/library/trash`](#post-apilibrarytrash) | Delete papers to the trash | browser session or API key, anyone signed in |
| POST | [`/api/library/trash/empty`](#post-apilibrarytrashempty) | Empty the trash | browser session or API key, anyone signed in |
| POST | [`/api/library/trash/restore`](#post-apilibrarytrashrestore) | Put papers back from the trash | browser session or API key, anyone signed in |
| GET | [`/api/paper`](#get-apipaper) | One paper | browser session or API key, anyone signed in |
| GET | [`/api/paper/pdf`](#get-apipaperpdf) | A paper's PDF | browser session or API key, anyone signed in |
| GET | [`/api/papers`](#get-apipapers) | Search the library | browser session or API key, anyone signed in |
| GET | [`/api/papers/lists`](#get-apipaperslists) | The lists a search can cover | browser session or API key, anyone signed in |
| GET | [`/api/papers/recent`](#get-apipapersrecent) | Papers added lately | browser session or API key, anyone signed in |
| GET | [`/api/version`](#get-apiversion) | The library's version token | browser session or API key, anyone signed in |

### POST /api/exists

Which of these papers are in the library

The userscripts' question: which of these papers is in the library. A DOI settles it; a title is matched only without one. Called with an API key (Authorization: Bearer), so it needs no csrf_token; a browser session sends one like any other POST.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`papers_exist`](mcp.md#papers_exist) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `queries` | array of object | yes |  | The papers to look for: {"id", "title", "doi"} each. At most 5000. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `results` | array of object | yes |  | {"id", "exists", "title", "doi"} for each query, in order. |

### GET /api/library/export.bib

Your library as BibTeX

The papers of the library you read (or one collection, or one list) as BibTeX, for LaTeX and other reference managers. Details only: no notes or files.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A file to download. |
| Errors | 400, 401, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `collection` | query | string | no | at most 8 characters | Only this collection (its key), its subcollections and the papers in them. |
| `list` | query | string | no | at most 200 characters | Only the papers on this list (its slug). |

**Reply 200**: Success

Text, as `application/x-bibtex`.

### GET /api/library/export.json

Your library as CSL JSON

The papers of the library you read (or one collection, or one list) as CSL JSON, Zotero's mapping, for citation tools. Details only: no notes or files. Each entry's id is the paper's PRMA key.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A file to download. |
| Errors | 400, 401, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `collection` | query | string | no | at most 8 characters | Only this collection (its key), its subcollections and the papers in them. |
| `list` | query | string | no | at most 200 characters | Only the papers on this list (its slug). |

**Reply 200**: Success

Text, as `application/vnd.citationstyles.csl+json`.

### GET /api/library/export.ris

Your library as RIS

The papers of the library you read (or one collection, or one list) as RIS, with their notes, for Mendeley (File > Import > RIS), EndNote and other reference managers. No files; collections do not travel.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A file to download. |
| Errors | 400, 401, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `collection` | query | string | no | at most 8 characters | Only this collection (its key), its subcollections and the papers in them. |
| `list` | query | string | no | at most 200 characters | Only the papers on this list (its slug). |

**Reply 200**: Success

Text, as `application/x-research-info-systems`.

### GET /api/library/export.zip

Your library for Zotero

The library you read, one collection of it, or the papers on one list, as a .zip of Zotero RDF and the papers' files: every field, creators, tags, notes, collections, related links and attachments. Unzip it and use Zotero's File > Import. Each paper's Extra gets a line PRMA-Key: <key>, so importing it back here updates the same papers. Only a library kept on this server can be exported.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A .zip of a whole library to download or upload in pieces; an agent has no use for one. |
| Errors | 400, 401, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `collection` | query | string | no | at most 8 characters | Only this collection (its key), its subcollections and the papers in them. |
| `list` | query | string | no | at most 200 characters | Only the papers on this list (its slug). |

**Reply 200**: Success

Text, as `application/zip`.

### GET /api/library/import

Your library import's progress

Where an import into the library you write to stands: the upload, the check and the import.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A .zip of a whole library to download or upload in pieces; an agent has no use for one. |
| Errors | 401, 409, 429, 503 |

**Reply 200**: Success

[`LibraryImportStatus`](#libraryimportstatus).

### POST /api/library/import/cancel

Stop or discard a library import

Stops a running import after the file it is on (what is in stays in), or discards the upload.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A .zip of a whole library to download or upload in pieces; an agent has no use for one. |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`LibraryImportStatus`](#libraryimportstatus).

### POST /api/library/import/file

Upload a piece of a Zotero or Mendeley export

One piece of the .zip, in order: chunk_bytes long, but the last. Zotero makes the folder with File > Export Library... > Zotero RDF, Export Files ticked; zip that folder. A lone .rdf (no files) works too. From Mendeley (or another reference manager), send a BibTeX .bib or a .ris, alone or zipped with the PDFs it names: each file is found in the .zip by its name.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A .zip of a whole library to download or upload in pieces; an agent has no use for one. |
| Errors | 400, 401, 403, 409, 413, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `size` | query | integer | no | 1 to 214748364800; default `1` | The whole .zip's size in bytes. |
| `offset` | query | integer | no | at least 0 | Where this piece starts: a multiple of chunk_bytes. 0 starts the upload over. |
| `X-CSRF-Token` | header | string | no |  | From GET /api/me. Browser sessions only. |

**Request body**

Raw bytes, as `application/octet-stream`.

**Reply 200**: Success

[`LibraryImportStatus`](#libraryimportstatus).

### POST /api/library/import/run

Check or import an uploaded Zotero or Mendeley export

Starts in the background; GET /api/library/import says how it goes. A check (apply false) writes nothing and reports what would be added and updated. A paper already in the library (its PRMA-Key line, else its DOI, else its title, year and first author) is updated, not added again; notes and files it already has are not added again.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A .zip of a whole library to download or upload in pieces; an agent has no use for one. |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `apply` | boolean | no |  | false: only check, and report what would change. true: import. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 202**: Success

[`LibraryImportStatus`](#libraryimportstatus).

### GET /api/library/links

What a paper's links need

What the page needs to build a paper's links.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: Settings for drawing the page's links, not something an agent acts on. |
| Errors | 401, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `proxy_url` | string | yes |  | library.proxy_url: the prefix a paper's publisher link goes through. Empty for none. |

### POST /api/library/merge

Merge papers saved twice

One paper out of several copies: the others' attachments (their PDFs too) and notes move under the one kept, its empty fields are filled from them, their tags and collections are added to it, and their rows on every list become its row. The others go to the trash, where they can be put back; their attachments stay with the kept paper.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: Which papers a library keeps is a person's decision. |
| Errors | 400, 401, 403, 404, 409, 424, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `keep` | string | no |  | The paper to keep. Empty: the one with a DOI, a PDF and authors, else the first added. |
| `keys` | array of string | no |  | The papers to merge into one, as search_library gives their keys: at least two. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `kept` | string | yes |  | The paper kept. |
| `lists` | integer | yes |  | How many lists had a merged paper's row turned into the kept paper's. |
| `merged` | array of string | yes |  | The papers merged into it, now in the trash. |
| `moved` | integer | yes |  | How many attachments and notes moved to the kept paper. |

### GET /api/library/status

How the library is doing

Whether the catalogue has read Zotero yet, how many papers it holds, how many have their text indexed, and any error.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`library_status`](mcp.md#library_status) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `error` | string | yes |  |  |
| `papers` | integer | yes |  |  |
| `ready` | boolean | yes |  |  |
| `rev` | integer | yes |  |  |
| `text_pending` | integer | yes |  |  |
| `with_text` | integer | yes |  |  |

### GET /api/library/stream

When the library moves

Server-sent events: "changed" when papers were added, changed or removed, "progress" while full text is being indexed. The page fetches what it shows again.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A live event stream for the page; library_version is the polling equivalent. |
| Errors | 401, 429, 503 |

**Reply 200**: Success

Text, as `text/event-stream`.

### GET /api/library/transfer

Moving your library to and from Zotero

Whether the library you read can be exported and whether you can import into the library you write to, and the collections an export can be limited to.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A .zip of a whole library to download or upload in pieces; an agent has no use for one. |
| Errors | 401, 429, 503 |

**Reply 200**: Success

[`LibraryTransfer`](#librarytransfer).

### GET /api/library/trash

Papers in the trash

The papers deleted from the library and not yet emptied out of the trash. They are hidden from the library, search and the add-ins until put back.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`library_trash`](mcp.md#library_trash) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `papers` | array of object | yes |  | What the trash holds, newest deleted first. |
| `papers[].authors` | array of string | no |  |  |
| `papers[].deleted_at` | string | no |  | When it went into the trash (ISO 8601, UTC). |
| `papers[].deleted_by` | string | no |  |  |
| `papers[].doi` | string | no |  |  |
| `papers[].journal` | string | no |  |  |
| `papers[].key` | string | yes |  |  |
| `papers[].title` | string | yes |  |  |
| `papers[].year` | any | no |  |  |
| `total` | integer | yes |  |  |

### POST /api/library/trash

Delete papers to the trash

Into the trash: hidden from the library, search and the add-ins, and put back with /api/library/trash/restore until the trash is emptied. Nothing is written to Zotero or a ZoteroWebDAV server.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: Which papers a library keeps is a person's decision. |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `keys` | array of string | no |  | The papers' keys, as search_library gives them. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `keys` | array of string | yes |  | The papers that moved: the others were already where asked. |
| `total` | integer | yes |  | How many papers the trash holds now. |

### POST /api/library/trash/empty

Empty the trash

Out of the trash for good: the papers named, or every paper in it. They stay hidden and cannot be put back (saving one to the library again brings it back). Only a library this server keeps deletes them for real; Zotero and ZoteroWebDAV libraries are left as they are.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: Deleting papers for good is a person's decision. |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `keys` | array of string | no |  | The papers to empty out. Empty: the whole trash. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `keys` | array of string | yes |  | The papers that moved: the others were already where asked. |
| `total` | integer | yes |  | How many papers the trash holds now. |

### POST /api/library/trash/restore

Put papers back from the trash

Out of the trash and back in the library, as they were.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: Which papers a library keeps is a person's decision. |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `keys` | array of string | no |  | The papers' keys, as search_library gives them. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `keys` | array of string | yes |  | The papers that moved: the others were already where asked. |
| `total` | integer | yes |  | How many papers the trash holds now. |

### GET /api/paper

One paper

One paper in full: everything the library knows of it. A paper only on a scratch list is found too.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`get_paper`](mcp.md#get_paper) |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key` | query | string | no |  | The paper's Zotero key, from search_library. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `paper` | object | yes |  |  |

### GET /api/paper/pdf

A paper's PDF

The paper's first PDF that is on disk, to open in the browser.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: The file itself, for a browser to show. |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key` | query | string | no |  | The paper's Zotero key, from search_library. |

**Reply 200**: Success

Text, as `application/pdf`.

### GET /api/papers

Search the library

Search the papers in the Zotero library, a page at a time. mode "text" (default) is boolean full-text search over title, authors, abstract and the PDF's text: words are ANDed, OR between alternatives, -word or NOT word excludes, "a phrase" is literal. mode "title" finds a half-remembered title, typos and all, or a pasted DOI. on searches one list instead.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`search_library`](mcp.md#search_library) |
| Errors | 400, 401, 404, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `q` | query | string | no |  | The search. Empty lists every paper. Read up to 500 characters. |
| `mode` | query | string | no | one of `text`, `title`; default `text` | "text" (default): boolean full-text search. "title": a half-remembered title, typos and all, or a DOI. |
| `sort` | query | string | no | one of `relevance`, `added`, `year`, `title`, `journal`, `authors`; default `relevance` | Default relevance. authors orders by the first author. |
| `dir` | query | string | no | one of `asc`, `desc`; default `desc` | Default desc. |
| `has` | query | string | no |  | Only papers with: "code" (code links found), "data" (dataset links or names), "no_text" (no PDF text), "no_openalex" (OpenAlex has no record, or the lookup failed). Several, comma-separated, must all hold. |
| `on` | query | string | no |  | A list's slug: only the papers on it (not its staging shelf). A scratch list's papers are found too, marked scratch, though they are not in your library. Empty: the whole library. |
| `limit` | query | integer | no | 1 to 1000; default `50` | Papers to return. Default 50. |
| `offset` | query | integer | no | at least 0 | Papers to skip: the next value of the previous page. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `fuzzy` | boolean | yes |  | Whether the matches are near ones, not exact. |
| `next` | integer or null | yes |  | Offset of the next page, or null on the last one. |
| `papers` | array of object | yes |  | Each paper as the library has it, with score (its relevance, or null) and content (what is ready of it, as content_badges gives it; null before its first stage is queued). |
| `status` | object | yes |  |  |
| `status.error` | string | yes |  |  |
| `status.papers` | integer | yes |  |  |
| `status.ready` | boolean | yes |  |  |
| `status.rev` | integer | yes |  |  |
| `status.text_pending` | integer | yes |  |  |
| `status.with_text` | integer | yes |  |  |
| `total` | integer | yes |  |  |

### GET /api/papers/lists

The lists a search can cover

Every list GET /api/papers and GET /api/papers/recent take as on, with how many of its papers you can find and cite there. The citation add-ins fill their "Search in" menu from it.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: For the add-ins' menu; list_lists has the lists. |
| Errors | 401, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `lists` | array of object | yes |  | Each list as {slug, name, kind, count}: kind is "list" or "scratch", count the papers a search of it covers. The main list first, the scratch lists last. |

### GET /api/papers/recent

Papers added lately

Papers in order of when they were added to Zotero, newest first (only the last days, if days is set), leaving out those already on the list not_on names: "what did I save lately that isn't on this list yet?". Page through with offset and next. Read from the live catalogue, so a paper saved seconds ago is there.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`recent_papers`](mcp.md#recent_papers) |
| Errors | 400, 401, 404, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `days` | query | integer | no | 0 to 3650 | How far back, in days. 0 (default): every paper, newest first. |
| `not_on` | query | string | no |  | A list's slug: leave out the papers already on it. |
| `on` | query | string | no |  | A list's slug: only the papers on it (not its staging shelf). A scratch list's papers are found too, marked scratch, though they are not in your library. Empty: the whole library. |
| `limit` | query | integer | no | 1 to 1000; default `50` | Papers to return. Default 50. |
| `offset` | query | integer | no | at least 0 | Papers to skip: the next value of the previous page. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `next` | integer or null | yes |  | Offset of the next page, or null on the last one. |
| `on_list` | integer | no |  | How many papers not_on's list already holds (0 without not_on). |
| `papers` | array of object | yes |  | Each paper as the library has it, with content (what is ready of it, as content_badges gives it; null before its first stage is queued). |
| `total` | integer | yes |  |  |

### GET /api/version

The library's version token

A token that changes whenever the library does, so a userscript can poll cheaply and re-ask only then.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`library_version`](mcp.md#library_version) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `papers` | integer | yes |  |  |
| `version` | string | yes |  | Changes whenever the library does. |

## Lists

| Method | Path | Summary | Who may call |
|---|---|---|---|
| POST | [`/api/cite`](#post-apicite) | Cite papers | browser session or API key, anyone signed in |
| POST | [`/api/cite/adopt`](#post-apiciteadopt) | Find citations written as text | browser session or API key, anyone signed in |
| POST | [`/api/cite/document`](#post-apicitedocument) | Cite a whole document | browser session or API key, anyone signed in |
| GET | [`/api/cite/styles`](#get-apicitestyles) | The citation styles | browser session or API key, anyone signed in |
| GET | [`/api/lists`](#get-apilists) | List the lists | browser session or API key, anyone signed in |
| POST | [`/api/lists`](#post-apilists) | Make a new list | browser session or API key, anyone signed in |
| GET | [`/api/lists/deleted`](#get-apilistsdeleted) | Deleted lists | browser session or API key, anyone signed in |
| GET | [`/api/lists/export.zip`](#get-apilistsexportzip) | Every list as CSVs | browser session or API key, anyone signed in |
| GET | [`/api/lists/schema`](#get-apilistsschema) | List ops reference | browser session or API key, anyone signed in |
| GET | [`/api/lists/stream`](#get-apilistsstream) | When a list changes | browser session or API key, anyone signed in |
| POST | [`/api/lists/unzip`](#post-apilistsunzip) | Read a .zip of list CSVs | browser session or API key, anyone signed in |
| GET | [`/api/lists/{slug}`](#get-apilistsslug) | Read a list | browser session or API key, anyone signed in |
| POST | [`/api/lists/{slug}/delete`](#post-apilistsslugdelete) | Delete a list | browser session or API key, anyone signed in |
| GET | [`/api/lists/{slug}/export.csv`](#get-apilistsslugexportcsv) | A list as CSV | browser session or API key, anyone signed in |
| POST | [`/api/lists/{slug}/export.csv`](#post-apilistsslugexportcsv) | Some of a list as CSV | browser session or API key, anyone signed in |
| GET | [`/api/lists/{slug}/history`](#get-apilistsslughistory) | A list's past versions | browser session or API key, anyone signed in |
| GET | [`/api/lists/{slug}/history/{rev}`](#get-apilistsslughistoryrev) | One past version of a list | browser session or API key, anyone signed in |
| POST | [`/api/lists/{slug}/lock`](#post-apilistssluglock) | Make a list view-only, or editable | browser session or API key, anyone signed in |
| POST | [`/api/lists/{slug}/ops`](#post-apilistsslugops) | Change a list | browser session or API key, anyone signed in |
| GET | [`/api/lists/{slug}/remaining`](#get-apilistsslugremaining) | Library papers not on a list | browser session or API key, anyone signed in |
| POST | [`/api/lists/{slug}/rename`](#post-apilistsslugrename) | Rename a list | browser session or API key, anyone signed in |
| POST | [`/api/lists/{slug}/restore`](#post-apilistsslugrestore) | Put a past version back | browser session or API key, anyone signed in |
| GET | [`/api/lists/{slug}/rows`](#get-apilistsslugrows) | A list as flat rows | browser session or API key, anyone signed in |
| GET | [`/api/lists/{slug}/scratch`](#get-apilistsslugscratch) | How sending papers to a scratch list is going | browser session or API key, anyone signed in |
| POST | [`/api/lists/{slug}/scratch`](#post-apilistsslugscratch) | Send papers to a scratch list | browser session or API key, anyone signed in |
| POST | [`/api/lists/{slug}/scratch/cancel`](#post-apilistsslugscratchcancel) | Stop sending papers to a scratch list | browser session or API key, anyone signed in |
| POST | [`/api/lists/{slug}/scratch/fill`](#post-apilistsslugscratchfill) | Fetch a scratch list's papers that have no copy here | browser session or API key, anyone signed in |
| POST | [`/api/lists/{slug}/scratch/promote`](#post-apilistsslugscratchpromote) | Import papers from a scratch list into your library | browser session or API key, anyone signed in |
| POST | [`/api/lists/{slug}/scratch/retry`](#post-apilistsslugscratchretry) | Retry the papers that did not reach a scratch list | browser session or API key, anyone signed in |
| POST | [`/api/lists/{slug}/undelete`](#post-apilistsslugundelete) | Put a deleted list back | browser session or API key, anyone signed in |
| POST | [`/api/refs/parse`](#post-apirefsparse) | Read a reference list | browser session or API key, anyone signed in |
| POST | [`/api/sheet/csv`](#post-apisheetcsv) | Read a Google Sheet | browser session or API key, anyone signed in |

### POST /api/cite

Cite papers

Each paper's in-text and full citation in a CSL style. A paper with no citation (not in your library or on the list, or with no author) gets empty ones; 404 when no paper sent is in your library or on the list.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`cite_papers`](mcp.md#cite_papers) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `keys` | array of string | yes |  | The papers' keys. At most 5000. |
| `list` | string | no |  | A list's slug: papers not in the library are cited from their row on it. |
| `style` | string | no |  | A CSL style from GET /api/cite/styles. Default: the list's, else library.cite_style. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `cites` | object | yes |  | {key: {intext, full}}. |
| `style` | string | yes |  |  |

### POST /api/cite/adopt

Find citations written as text

Citations written into a document as plain text -- pasted from elsewhere, or managed citations copied without their marker -- found and matched to your library, so a citation add-in's Refresh can make them managed. Author-date citations match by first author and year; numbers match against a reference list written in the document, else the document's own managed numbering. A citation written into the sentence ("Smith (2020) showed") is left alone. Nothing is changed: the add-in wraps what it is sure of and asks about the rest.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`cite_adopt`](mcp.md#cite_adopt) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `clusters` | array of array of string | no |  | The document's managed citations in order, named as in POST /api/cite/document. Their numbers and 2020a / 2020b settle what a copied citation names. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `ignore` | array of string | no |  | Citation texts the person chose to leave as text: not reported unless sure. |
| `offsets` | string | no |  | "utf16": sup and the reply's start / end count UTF-16 code units, as JavaScript strings do (a character outside the Basic Multilingual Plane, such as an emoji, counts 2). Default: Unicode code points. |
| `paragraphs` | array of object | yes |  | The document's text, one entry per paragraph (or cell, or text box): {id, text, sup?}. id is any value the add-in uses to find the paragraph again; the reply echoes it. The text of managed citations and of the managed bibliography is replaced by spaces of the same length. sup lists the [start, end) offsets of superscript runs. At most 20000 paragraphs and 2,000,000 characters. |
| `style` | string | no |  | A CSL style from GET /api/cite/styles. Default: library.cite_style. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `format` | string | yes |  | How the style writes a citation: "author", "bracket", "paren", "sup" or "note". |
| `found` | array of object | yes |  | Each citation written as text, in document order: {paragraph (its id), start, end, text, status, keys?, items}. status is "sure" (keys names the papers, in order: wrap it), "unsure" (some item matched several papers) or "none" (some item matched none). items has one entry per paper cited: {text, candidates: [{name, key, zkey, title, authors, year}], more, hint}; name is what a citation names the paper by, hint the reference-list entry when it is not in the library. |
| `more` | boolean | yes |  | More citations than one reply reports (400); refresh again after adopting these. |
| `reflist` | any | yes |  | A reference list written as text: {paragraphs (their ids), total, matched}, or null. |
| `style` | string | yes |  |  |

### POST /api/cite/document

Cite a whole document

A document's citations rendered together, as a word processor needs them: numeric styles number papers by first appearance and reuse the number, several papers cited at one place make one citation, papers that would read alike get 2020a / 2020b, and the bibliography holds each cited paper once in the style's order. Papers come from your library (the same one GET /api/papers searches), or from a scratch list. The Word add-in (/word/) and the Google Docs add-on call this.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`cite_document`](mcp.md#cite_document) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `clusters` | array of array of string | yes |  | The document's citations in the order they appear, each a list of the papers cited together, named by key, Zotero key (zkey) or DOI, e.g. [["ABCD1234"], ["EFGH5678", "ABCD1234"]]. Replies name them the same way. At most 2000, of at most 50 papers each. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `format` | string | no |  | "runs" also gives each citation and bibliography entry as runs, [{text, italic, bold, superscript, subscript, smallCaps}], for a client that cannot parse HTML (the Google Docs add-on). Default: html only. |
| `style` | string | no |  | A CSL style from GET /api/cite/styles. Default: library.cite_style. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `bibliography` | array of object | yes |  | Every cited paper once, in the style's order: {key, html, text}, plus runs when format is "runs". |
| `clusters` | array of object | yes |  | One per cluster sent, in order: {html, text, missing}, plus runs when format is "runs". html keeps the style's italics and superscripts; missing lists the cluster's keys that could not be cited. |
| `hanging` | boolean | yes |  | The style indents each bibliography entry's later lines (a hanging indent). |
| `missing` | array of string | yes |  | Keys that could not be cited: not in your library or on a scratch list, or no author and no editor. |
| `note` | boolean | yes |  | A note style (e.g. Chicago full note): each citation belongs in a footnote. |
| `style` | string | yes |  | The style used: the one asked for when usable, else the default. |

### GET /api/cite/styles

The citation styles

The CSL styles on this server, usable or not (with why), and the default.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`cite_styles`](mcp.md#cite_styles) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `default` | string | yes |  |  |
| `styles` | array of any | yes |  |  |

### GET /api/lists

List the lists

Every curated list, the main one first: slug, name, rev (its version number), how many papers it holds, and whether it is view-only.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`list_lists`](mcp.md#list_lists) |
| Errors | 400, 401, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `limit` | query | integer | no | 1 to 1000; default `200` | Rows to return. Default 200. |
| `offset` | query | integer | no | at least 0 | Rows to skip: the next value of the previous page. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `lists` | array of object | yes |  |  |
| `new_list` | object | no |  | What a new list starts with: its columns ({id, label}), so an import can be planned against it. |
| `next` | integer or null | yes |  | Offset of the next page, or null on the last one. |
| `total` | integer | yes |  |  |

### POST /api/lists

Make a new list

A new list: empty, a full copy of the list `from` names, a copy of only the rows `keys` names, or one started with `ops` (an import).

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: An agent edits lists; which lists exist is a person's decision. |
| Errors | 400, 401, 403, 404, 410, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `from` | string | no |  | Copy this list (its slug) instead of starting empty. |
| `keys` | array of string or null | no |  | With from: copy only these rows (keys), and only the tags they use. |
| `kind` | string | no | one of `list`, `scratch`; default `list` | "scratch" makes a scratch pad: papers sent to it (POST /api/lists/<slug>/scratch) are imported and worked out in full, but join nobody's library until imported (POST /api/lists/<slug>/scratch/promote). Not with from or ops. |
| `name` | string | yes |  | The new list's name. |
| `ops` | array of object or null | no |  | Start the new list with these ops (as POST /api/lists/<slug>/ops takes them), e.g. a CSV import. Checked first: when one fails nothing is made and the answer names it. Not with from. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `list` | object | yes |  |  |

### GET /api/lists/deleted

Deleted lists

The lists in the trash, most recently deleted first. Each can be put back for 30 days.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: Which lists exist is a person's decision. |
| Errors | 401, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `days` | integer | yes |  | How long a deleted list can be put back. |
| `lists` | array of object | yes |  |  |

### GET /api/lists/export.zip

Every list as CSVs

Every list (not the Library, not the trash) as one CSV each, as Export CSV makes them, in a .zip. Each file is named after its list, so the import names the new lists the same.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A file to download; list_rows gives the same rows as data. |
| Errors | 401, 429, 503 |

**Reply 200**: Success

Text, as `application/zip`.

### GET /api/lists/schema

List ops reference

Every op POST /api/lists/{slug}/ops takes, with its parameters, plus how rows and positions are named.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`list_schema`](mcp.md#list_schema) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `about` | string | yes |  |  |
| `auth` | string | yes |  |  |
| `endpoints` | map of string | yes |  |  |
| `examples` | any | no |  |  |
| `ops` | any | no |  |  |
| `position` | any | no |  |  |
| `responses` | any | no |  |  |
| `row_selector` | any | no |  |  |

### GET /api/lists/stream

When a list changes

Server-sent events: "list" {slug, rev, by} whenever any list changes.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A live event stream for the page; get_list's rev says the same when asked. |
| Errors | 401, 429, 503 |

**Reply 200**: Success

Text, as `text/event-stream`.

### POST /api/lists/unzip

Read a .zip of list CSVs

The CSVs in a .zip, as text, for the page's import: it plans each one as a new list, as it does a single CSV. Nothing is changed.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: It reads a file for the page's import dialog; POST /api/lists makes the lists. |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `file` | string | yes |  | A .zip of CSVs (Export all makes one), base64. At most 20 MB. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `files` | array of map of string | yes |  | Each .csv in it, in order: {name, text}. Folders and other files are skipped. |

### GET /api/lists/{slug}

Read a list

One list in full (a slug it was renamed away from answers the list as it is now): its document (rows in order, each with key, title, year, tags and cells; columns; the tag vocabulary with colours), its rev, and what the library knows of each row.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`get_list`](mcp.md#get_list) |
| Errors | 400, 401, 404, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `list` | object | yes |  |  |

### POST /api/lists/{slug}/delete

Delete a list

Into the trash: off the picker and its link, its versions kept. It can be put back for 30 days. The main list cannot be deleted.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: Which lists exist is a person's decision. |
| Errors | 400, 401, 403, 404, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `list` | object | yes |  |  |

### GET /api/lists/{slug}/export.csv

A list as CSV

The list as CSV in its order: #, DOI_or_Key, Cite, Title, Year, Tags, <columns>, MD_File.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A file to download; list_rows gives the same rows as data. |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |
| `keys` | query | string | no |  | Only these rows: their keys, comma-separated. Leave out for every row. |

**Reply 200**: Success

Text, as `text/csv`.

### POST /api/lists/{slug}/export.csv

Some of a list as CSV

The list as CSV in its order: #, DOI_or_Key, Cite, Title, Year, Tags, <columns>, MD_File. The rows to export are in the body.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A file to download; list_rows gives the same rows as data. |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `keys` | array of string or null | no |  | Only these rows, by key: the page's filter can be thousands, too long for a URL. |

**Reply 200**: Success

Text, as `text/csv`.

### GET /api/lists/{slug}/history

A list's past versions

The kept versions of a list (the last 40), newest first: rev, when, by whom, row and shelf counts. Version N is the list as it stood before the change that made rev N+1.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`list_history`](mcp.md#list_history) |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |
| `limit` | query | integer | no | 1 to 1000; default `200` | Versions to return. Default 200. |
| `offset` | query | integer | no | at least 0 | Versions to skip. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `next` | integer or null | yes |  | Offset of the next page, or null on the last one. |
| `total` | integer | yes |  |  |
| `versions` | array of object | yes |  |  |

### GET /api/lists/{slug}/history/{rev}

One past version of a list

One kept version of a list, with its whole document.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`list_version`](mcp.md#list_version) |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |
| `rev` | path | integer | yes | at least 1 | The version's rev, from list_history. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `version` | object | yes |  |  |

### POST /api/lists/{slug}/lock

Make a list view-only, or editable

View-only for everyone: ops then answer 403 (dry runs still work). Not a change to its document, so its rev stays put.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: Which lists may change is a person's decision. |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `locked` | boolean | yes |  | true: view-only for everyone; ops then answer 403. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `list` | object | yes |  |  |
| `ok` | boolean | yes |  |  |

### POST /api/lists/{slug}/ops

Change a list

Run a batch of ops against a list, atomically: every op succeeds and the list is saved once, or nothing is saved and the answer names the op that failed. Rows are named by key, DOI or "#N" (position). Examples: {"op":"add","paper":"<key or DOI or title>","at":"top"}, {"op":"move","row":"#12","to":1}, {"op":"tag","rows":["#1","#2"],"add":["premier"]}, {"op":"set_cell","row":"#1","col":"Notes","value":"key paper","mode":"append"}. dry_run previews; if_rev refuses the batch when the list moved since you read it. Every change keeps the previous version, so a removal can be put back.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`list_ops`](mcp.md#list_ops) |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `dry_run` | boolean | no |  | Preview: run the ops and answer, but save nothing. |
| `if_rev` | integer or null | no |  | Refuse the batch when the list has moved past this rev since you read it. |
| `ops` | array of object | yes |  | The ops, in order: {op, ...} each. GET /api/lists/schema names them all. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `changed` | boolean | yes |  |  |
| `list` | object or null | no |  | The list afterwards. Left out of the MCP tool's answer: get_list has it. |
| `mirrored` | array of object | no |  | The other lists the tag and cell edits were made on too: {slug, name, papers} (or skipped: "locked"); and {filled, from} when papers arriving here were given what other lists say about them. |
| `ok` | boolean | yes |  |  |
| `results` | array of any | yes |  |  |
| `rev` | integer | yes |  |  |

### GET /api/lists/{slug}/remaining

Library papers not on a list

Every library paper not on the list (or its shelf), newest added first: what import_remaining picks from, in the order its range counts.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`list_remaining`](mcp.md#list_remaining) |
| Errors | 400, 401, 404, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `papers` | array of object | yes |  | {key, title, doi, year, journal, mods}, newest added first. |
| `total` | integer | yes |  |  |

### POST /api/lists/{slug}/rename

Rename a list

A new name, and the slug it makes (the old slug still answers, for links sent before). The main list keeps its slug.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: Which lists exist, and what they are called, is a person's decision. |
| Errors | 400, 401, 403, 404, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `name` | string | yes |  | The new name. The slug follows it; the old one keeps working as a link. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `list` | object | yes |  |  |

### POST /api/lists/{slug}/restore

Put a past version back

Put a kept version back as a new version, so it can be undone too. Refused while the list is view-only.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: Restoring is done from the page, by a person. |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `rev` | integer | yes |  | The kept version to put back. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `list` | object or null | yes |  |  |
| `ok` | boolean | yes |  |  |
| `rev` | integer | yes |  |  |

### GET /api/lists/{slug}/rows

A list as flat rows

The list as flat rows, each with its position and its cells under their column labels, filtered like the page's filter and tag bar.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`list_rows`](mcp.md#list_rows) |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |
| `q` | query | string | no |  | A text filter. Read up to 500 characters. |
| `tags` | query | string | no |  | Tags to filter by, comma-separated. |
| `match` | query | string | no | one of `any`, `all`, `none`; default `any` | How the tags combine. Default any. |
| `shelf` | query | string | no |  | 1 or true: the staging shelf instead of the list. |
| `limit` | query | integer | no | 1 to 500; default `500` | Rows to return. Default 500. |
| `offset` | query | integer | no | at least 0 | Rows to skip. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `columns` | array of object | yes |  |  |
| `list` | integer | yes |  | How many rows the list holds. |
| `offset` | integer | yes |  |  |
| `options` | object | yes |  |  |
| `rev` | integer | yes |  |  |
| `rows` | array of object | yes |  |  |
| `shelf` | integer | yes |  | How many rows are on its staging shelf. |
| `slug` | string | yes |  |  |
| `tags` | array of object | yes |  |  |
| `total` | integer | yes |  |  |

### GET /api/lists/{slug}/scratch

How sending papers to a scratch list is going

Your import onto this scratch list: a row per URL, DOI or arXiv id sent, with its state. Rows are kept a day after the import ends.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`scratch_status`](mcp.md#scratch_status) |
| Errors | 400, 401, 404, 409, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |

**Reply 200**: Success

[`ImportStatus`](#importstatus).

### POST /api/lists/{slug}/scratch

Send papers to a scratch list

Imports each paper a URL, DOI or arXiv id names onto a scratch list: its details, its PDF where one can be had, and everything worked out from it (methods, code, datasets, figures, text), but into nobody's library. Papers you already have, or already on the scratch pad, are put on the list as they are. Whoever likes some imports them into their own library with POST /api/lists/<slug>/scratch/promote. At most 200 at once. Runs in the background: GET /api/lists/<slug>/scratch says how it goes.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`scratch_add`](mcp.md#scratch_add) |
| Errors | 400, 401, 403, 404, 409, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `text` | string | no | at most 400000 characters | URLs, DOIs or arXiv ids, one a line (or separated by spaces). |
| `urls` | array of string | no |  | The same, as a list. |

**Reply 202**: Success

[`ImportStatus`](#importstatus).

### POST /api/lists/{slug}/scratch/cancel

Stop sending papers to a scratch list

Stops after the paper under way; the ones still waiting are marked cancelled. What arrived stays.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: The scratch list's Stop button. |
| Errors | 400, 401, 403, 404, 409, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`ImportStatus`](#importstatus).

### POST /api/lists/{slug}/scratch/fill

Fetch a scratch list's papers that have no copy here

A paper put on a scratch list by reference (an edit, not POST /api/lists/<slug>/scratch) has no copy on the scratch pad, so no PDF and nothing worked out. This imports each such paper by its DOI, with its PDF where one can be had, onto the scratch pad. The rows stay as they are. Nothing happens when every paper has a copy. At most 200 at once: call it again for the rest. GET /api/lists/<slug>/scratch says how it goes.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`scratch_fill`](mcp.md#scratch_fill) |
| Errors | 400, 401, 403, 404, 409, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 202**: Success

[`ImportStatus`](#importstatus).

### POST /api/lists/{slug}/scratch/promote

Import papers from a scratch list into your library

Imports the papers named (keys, or range by position) from a scratch list into your own library, with their PDFs and everything already worked out for them. Papers you already have are skipped. The rows stay on the scratch list, now in your library; removing a row afterwards no longer deletes anything of yours.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`scratch_promote`](mcp.md#scratch_promote) |
| Errors | 400, 401, 403, 404, 409, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `keys` | array of string | no |  | The papers to import: their row keys. |
| `range` | string | no | at most 2000 characters | Or by position on the list: "1-40, 55". With keys, a paper must be in both. |

**Reply 200**: Success

[`PromoteReply`](#promotereply).

### POST /api/lists/{slug}/scratch/retry

Retry the papers that did not reach a scratch list

Sends again the URLs whose rows ended as login (behind your library proxy's sign-in) or failed.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: The scratch list's Retry button; an agent sends the papers again with scratch_add. |
| Errors | 400, 401, 403, 404, 409, 410, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 202**: Success

[`ImportStatus`](#importstatus).

### POST /api/lists/{slug}/undelete

Put a deleted list back

Out of the trash, at the slug it had.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: Which lists exist is a person's decision. |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `slug` | path | string | yes |  | The list's slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `list` | object | yes |  |  |

### POST /api/refs/parse

Read a reference list

A pasted or dropped reference list, read and matched to the library: a preview of what the stage op puts on the shelf.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`parse_refs`](mcp.md#parse_refs) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `file` | string | no |  | Or a .docx or .txt file, base64. At most 10 MB. |
| `text` | string | no |  | A pasted reference list. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `max` | integer | yes |  |  |
| `refs` | array of any | yes |  |  |
| `text` | string | yes |  | What was read, so a dropped file can go on to the stage op. |

### POST /api/sheet/csv

Read a Google Sheet

A public Google Sheet's rows, and the links behind its cells, for an import. The request always goes to docs.google.com's own export, built from the sheet ID alone, so nothing else can be fetched. At most 20 MB.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: It reads a sheet for the page's import dialog; list_ops imports rows. |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `url` | string | yes |  | A Google Sheets link, shared as Anyone with the link. Only its sheet ID (and gid) are used. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `links` | array of any or null | no |  | Per row: null, or {column index: [[text, url or null], ...]} for each cell with links behind its text. |
| `links_error` | string | no |  | Why the links could not be read, when they could not (the rows still came). |
| `rows` | array of array of string | yes |  | The sheet's tab as rows of cells, the header first. |

## Missing papers

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/missing`](#get-apimissing) | Search the papers you do not have | browser session or API key, anyone signed in |
| GET | [`/api/missing/authors`](#get-apimissingauthors) | Who you cite most and lack | browser session or API key, anyone signed in |
| POST | [`/api/missing/skip`](#post-apimissingskip) | Skip or unskip missing papers | browser session or API key, anyone signed in |

### GET /api/missing

Search the papers you do not have

The missing pool: works your library cites, and works citing it, that are not in the library, with how many of your papers connect to each. Searched with the library's grammar, sorted on several columns, a page at a time. It fills in as each paper's OpenAlex stage lands.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`search_missing`](mcp.md#search_missing) |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `q` | query | string | no |  | The search, the library's boolean grammar. Read up to 500 characters. |
| `pool` | query | string | no | one of `all`, `refs`, `citing`; default `all` | "all" (default), "refs" (works your library cites), "citing" (works citing your library). |
| `sort` | query | string | no |  | Columns, most important first: "conn:desc,year:desc". Columns: relevance (only while searching), conn, cited_by, title, year. Default conn:desc. |
| `skipped` | query | string | no | one of `hide`, `show`; default `hide` | Default hide. |
| `paper` | query | string | no |  | Only this library paper's network: its references and citers that you lack. |
| `limit` | query | integer | no | 1 to 1000; default `100` | Rows to return. Default 100. |
| `offset` | query | integer | no | at least 0 | Rows to skip: the next value of the previous page. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `counts` | map of integer | yes |  | all, refs, citing: the same search on each tab. |
| `next` | integer or null | yes |  | Offset of the next page, or null on the last one. |
| `paper` | object or null | no |  | The library paper a network filter names. |
| `skipped` | integer | yes |  | How many matching works are skipped. |
| `total` | integer | yes |  |  |
| `works` | array of object | yes |  | wid, doi, title, journal, year, cited_by (OpenAlex), oa_pdf, authors, lib_cites (library papers citing it), cites_lib (library papers it cites), conn (their sum), score, skipped. |

### GET /api/missing/authors

Who you cite most and lack

The top 100 authors of the works your library cites and does not have, by summed connections then paper count.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`missing_authors`](mcp.md#missing_authors) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `authors` | array of object | yes |  | openalex, name, orcid, papers (in the pool), lib_cites (summed connections). |

### POST /api/missing/skip

Skip or unskip missing papers

Hide works from the Missing screen (a soft hide, undone by skip false), or bring them back.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`skip_missing`](mcp.md#skip_missing) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `skip` | boolean | no | default `true` | true hides them (default); false shows them again. |
| `wids` | array of string | yes |  | OpenAlex ids ("W123"). At most 1000. |

**Reply 200**: Success

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `changed` | integer | yes |  |  |

## Missing pool

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/missing/export.xlsx`](#get-apimissingexportxlsx) | The missing pool as a workbook | browser session or API key, anyone signed in |

### GET /api/missing/export.xlsx

The missing pool as a workbook

The old missing.xlsx, from the live pool: the top works by connections, the newest, the most cited, the top authors, and one sheet per saved search. Each row has its DOI, proxy and open-access links, year, journal and connections. Skipped works are left out.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A file to download. |
| Errors | 400, 401, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `top` | query | integer | no | 10 to 5000; default `1000` | Rows per sheet. Default 1000. |
| `searches` | query | boolean | no | default `true` | Also a sheet per saved search (default true). |

**Reply 200**: Success

Text, as `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`.

## Research log

| Method | Path | Summary | Who may call |
|---|---|---|---|
| POST | [`/api/research-log/check`](#post-apiresearch-logcheck) | Which papers in a research log you lack | browser session or API key, anyone signed in |

### POST /api/research-log/check

Which papers in a research log you lack

Reads a Markdown research log (# 03SEP2026 date headings, &nbsp;-separated blocks of a title line and its links), lifts each paper's DOI out of its links, and checks each the way /api/exists does: a DOI settles it, else the title. A DOI miss is retried by title and marked recovered.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`check_research_log`](mcp.md#check_research_log) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `list_only` | boolean | no |  | Only what the parser extracted, unchecked: for a log whose layout drifted. |
| `name` | string | no | at most 200 characters; default `research log` | The file's name, for the report. |
| `text` | string | yes | at most 8388608 characters | The log's Markdown. |

**Reply 200**: Success

[`ResearchLogCheck`](#researchlogcheck).

## Review

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/review/library`](#get-apireviewlibrary) | The review of your curated papers | browser session or API key, anyone signed in |
| GET | [`/api/review/missing`](#get-apireviewmissing) | The review of the papers you do not have | browser session or API key, anyone signed in |
| GET | [`/api/review/missing/work`](#get-apireviewmissingwork) | One missing work's abstract screen | browser session or API key, anyone signed in |
| GET | [`/api/review/paper`](#get-apireviewpaper) | One paper's review with its evidence | browser session or API key, anyone signed in |

### GET /api/review/library

The review of your curated papers

Every paper on a list or with a picked figure, screened against the three inclusion criteria (fMRI dominant, decodes, attention in the authors' own model), with the values the screener extracted. Papers are screened one at a time as the content queue reaches them; those not reached yet are waiting.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`list_review`](mcp.md#list_review) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

[`ReviewLibrary`](#reviewlibrary).

### GET /api/review/missing

The review of the papers you do not have

The Missing pool screened on title and abstract alone with the same criteria, thresholds sized for an abstract: the works screened in, the near misses (failing exactly one criterion), the excluded tallied by reason, and how well the abstract screen agrees with the full-text one on your own papers. The pool is screened in the background as it fills; progress says how far.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`list_review_missing`](mcp.md#list_review_missing) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

[`ReviewMissing`](#reviewmissing).

### GET /api/review/missing/work

One missing work's abstract screen

Screens one work of the Missing pool on its abstract: the verdict with its why, and every value the abstract states with its quote.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`get_review_missing_work`](mcp.md#get_review_missing_work) |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `wid` | query | string | no | at most 20 characters | The work's OpenAlex id (W...). |

**Reply 200**: Success

[`ReviewMissingWork`](#reviewmissingwork).

### GET /api/review/paper

One paper's review with its evidence

One candidate paper's review in full: every extracted value with the sentence it came from, and the alternatives.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`get_review`](mcp.md#get_review) |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key` | query | string | no | at most 200 characters | The paper's key. |

**Reply 200**: Success

[`ReviewPaper`](#reviewpaper).

## Saved searches

| Method | Path | Summary | Who may call |
|---|---|---|---|
| GET | [`/api/searches`](#get-apisearches) | The saved searches | browser session or API key, anyone signed in |
| POST | [`/api/searches`](#post-apisearches) | Save a search | browser session or API key, anyone signed in |
| POST | [`/api/searches/restore`](#post-apisearchesrestore) | Put a deleted search back | browser session or API key, anyone signed in |
| POST | [`/api/searches/try`](#post-apisearchestry) | Try a search before saving it | browser session or API key, anyone signed in |
| POST | [`/api/searches/{search}`](#post-apisearchessearch) | Change a saved search | browser session or API key, anyone signed in |
| POST | [`/api/searches/{search}/delete`](#post-apisearchessearchdelete) | Delete a saved search | browser session or API key, anyone signed in |
| GET | [`/api/searches/{search}/export`](#get-apisearchessearchexport) | A saved search's matches as a file | browser session or API key, anyone signed in |
| GET | [`/api/searches/{search}/run`](#get-apisearchessearchrun) | Run a saved search | browser session or API key, anyone signed in |

### GET /api/searches

The saved searches

Every saved search: a name, a boolean query and named groups of terms. The crawl and missing.xlsx use them.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`list_saved_searches`](mcp.md#list_saved_searches) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

[`SavedSearches`](#savedsearches).

### POST /api/searches

Save a search

A new saved search. A search that does not hold together is a 400 listing each problem with where it is.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`create_saved_search`](mcp.md#create_saved_search) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `description` | string | no | at most 2000 characters |  |
| `groups` | array of object | no |  | Named groups of terms: {name (letters, digits, _), mode: any \| all \| none \| at_least, terms: [phrases] (any / all / none), n and of: [group names] (at_least), required (default true: the paper must match it)}. A term is matched as one word of the search box is: folded, its last word a prefix, in the title, authors, journal, tags, abstract or full text. |
| `name` | string | yes | 1 to 120 characters | Its name, unique. |
| `query` | string | no | at most 2000 characters | A boolean query in the search box's grammar (AND, OR, NOT, -term, "phrase"). May be empty. |

**Reply 201**: Success

[`SavedSearch`](#savedsearch).

### POST /api/searches/restore

Put a deleted search back

Undo a delete: the search as it was, with its id.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: The page's undo; an agent makes the search again with create_saved_search. |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `search` | object | yes |  | The search as delete_saved_search answered it. |

**Reply 200**: Success

[`SavedSearch`](#savedsearch).

### POST /api/searches/try

Try a search before saving it

Run a search as sent, without saving it: what the editor shows as you type.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`try_saved_search`](mcp.md#try_saved_search) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `description` | string | no | at most 2000 characters |  |
| `groups` | array of object | no |  | Named groups of terms: {name (letters, digits, _), mode: any \| all \| none \| at_least, terms: [phrases] (any / all / none), n and of: [group names] (at_least), required (default true: the paper must match it)}. A term is matched as one word of the search box is: folded, its last word a prefix, in the title, authors, journal, tags, abstract or full text. |
| `limit` | integer | no | 1 to 2000; default `200` |  |
| `name` | string | no | at most 120 characters; default `Unsaved` |  |
| `pool` | string | no | one of `library`, `missing`, `both`; default `both` | "both" (default), "library" or "missing". |
| `query` | string | no | at most 2000 characters | A boolean query in the search box's grammar (AND, OR, NOT, -term, "phrase"). May be empty. |

**Reply 200**: Success

[`SavedSearchRun`](#savedsearchrun).

### POST /api/searches/{search}

Change a saved search

Replace a saved search's name, query, groups and description.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`update_saved_search`](mcp.md#update_saved_search) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `search` | path | string | yes | 1 to 120 characters | The search's id, or its name. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `description` | string | no | at most 2000 characters |  |
| `groups` | array of object | no |  | Named groups of terms: {name (letters, digits, _), mode: any \| all \| none \| at_least, terms: [phrases] (any / all / none), n and of: [group names] (at_least), required (default true: the paper must match it)}. A term is matched as one word of the search box is: folded, its last word a prefix, in the title, authors, journal, tags, abstract or full text. |
| `name` | string | yes | 1 to 120 characters | Its name, unique. |
| `query` | string | no | at most 2000 characters | A boolean query in the search box's grammar (AND, OR, NOT, -term, "phrase"). May be empty. |

**Reply 200**: Success

[`SavedSearch`](#savedsearch).

### POST /api/searches/{search}/delete

Delete a saved search

Delete a saved search. The answer is the search as it was, which POST /api/searches/restore puts back.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`delete_saved_search`](mcp.md#delete_saved_search) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `search` | path | string | yes | 1 to 120 characters | The search's id, or its name. |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`SavedSearch`](#savedsearch).

### GET /api/searches/{search}/export

A saved search's matches as a file

Every match, library and missing, as an .xlsx (a sheet each) or a Markdown list.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A file to download. |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `search` | path | string | yes | 1 to 120 characters | The search's id, or its name. |
| `format` | query | string | no | one of `xlsx`, `md`; default `xlsx` | "xlsx" (default) or "md". |

**Reply 200**: Success

Text, as `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`.

### GET /api/searches/{search}/run

Run a saved search

The library papers and missing works a saved search matches, and how many each of its groups matches alone.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`run_saved_search`](mcp.md#run_saved_search) |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `search` | path | string | yes | 1 to 120 characters | The search's id, or its name. |
| `pool` | query | string | no | one of `library`, `missing`, `both`; default `both` | "both" (default), "library" or "missing". |
| `limit` | query | integer | no | 1 to 2000; default `500` | Rows of each pool to return. Default 500, at most 2000. |

**Reply 200**: Success

[`SavedSearchRun`](#savedsearchrun).

## Screener

| Method | Path | Summary | Who may call |
|---|---|---|---|
| POST | [`/api/review/check`](#post-apireviewcheck) | Check screener rules without saving | browser session or API key, admins |
| GET | [`/api/review/guide`](#get-apireviewguide) | How screener rules are written | browser session or API key, admins |
| GET | [`/api/review/overrides`](#get-apireviewoverrides) | Hand-checked review values | browser session or API key, admins |
| POST | [`/api/review/overrides`](#post-apireviewoverrides) | Set a paper's hand-checked values | browser session or API key, admins |
| GET | [`/api/review/progress`](#get-apireviewprogress) | How far the screener has got | browser session or API key, admins |
| GET | [`/api/review/setups`](#get-apireviewsetups) | The screener's rule setups | browser session or API key, admins |
| POST | [`/api/review/setups`](#post-apireviewsetups) | Make a rule setup | browser session or API key, admins |
| GET | [`/api/review/setups/{setup}`](#get-apireviewsetupssetup) | One rule setup | browser session or API key, admins |
| POST | [`/api/review/setups/{setup}`](#post-apireviewsetupssetup) | Save a rule setup | browser session or API key, admins |
| POST | [`/api/review/setups/{setup}/activate`](#post-apireviewsetupssetupactivate) | Use a rule setup | browser session or API key, admins |
| POST | [`/api/review/setups/{setup}/delete`](#post-apireviewsetupssetupdelete) | Delete a rule setup | browser session or API key, admins |
| GET | [`/api/review/setups/{setup}/export`](#get-apireviewsetupssetupexport) | A rule setup as YAML | browser session or API key, admins |
| POST | [`/api/review/setups/{setup}/reset`](#post-apireviewsetupssetupreset) | Reset the default rule setup | browser session or API key, admins |
| POST | [`/api/review/test`](#post-apireviewtest) | Try the screener on one paper | browser session or API key, admins |

### POST /api/review/check

Check screener rules without saving

Whether rules load (every pattern compiles, every value has the right type): a whole document, a setup, or a setup with changes made. And how many papers using them would re-screen.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`check_screener_rules`](mcp.md#check_screener_rules) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `changes` | array of object or null | no |  | Changes to make to the setup's rules instead of sending them whole: [{path, value}] or [{path, remove: true}]. A change's path is how differences() names a place: keys joined by dots (thresholds.full.fmri_full_min.value), [name] for the item of a list whose name is that (extraction.fields[TR].patterns, datasets[NSD (Natural Scenes Dataset)]), [3] for an item by its place from 0, and [+] at the end to append. {path, value} sets it; {path, remove: true} takes it out. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `rules` | object or null | no |  | A whole rules document to check. |
| `setup` | string | no |  | A setup to check, or to make changes to first. |

**Reply 200**: Success

[`ReviewCheck`](#reviewcheck).

### GET /api/review/guide

How screener rules are written

What an agent needs to write a setup: how patterns, macros and templates work, the change-path syntax, and the document's schema.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`screener_rules_guide`](mcp.md#screener_rules_guide) |
| Errors | 401, 403, 429, 503 |

**Reply 200**: Success

[`ScreenerGuide`](#screenerguide).

### GET /api/review/overrides

Hand-checked review values

Values typed in by hand, by paper: each wins over what the screener extracted, whatever the setup, and flags the paper.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`list_review_overrides`](mcp.md#list_review_overrides) |
| Errors | 401, 403, 429, 503 |

**Reply 200**: Success

[`ReviewOverrides`](#reviewoverrides).

### POST /api/review/overrides

Set a paper's hand-checked values

Replaces one paper's overrides; sending no fields removes them. Nothing is re-screened: overrides apply when read.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`set_review_override`](mcp.md#set_review_override) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `fields` | map of string | yes |  | Field -> value. Empty values are dropped; none at all deletes the override. |
| `key` | string | yes | at least 1 characters | The paper's key (or its DOI). |

**Reply 200**: Success

[`ReviewOverrides`](#reviewoverrides).

### GET /api/review/progress

How far the screener has got

Candidates, and how many are screened under the setup in use, waiting, or failed.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`screener_progress`](mcp.md#screener_progress) |
| Errors | 401, 403, 429, 503 |

**Reply 200**: Success

[`ReviewProgress`](#reviewprogress).

### GET /api/review/setups

The screener's rule setups

Every named set of screener rules, and which one is in use.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`list_screener_setups`](mcp.md#list_screener_setups) |
| Errors | 401, 403, 429, 503 |

**Reply 200**: Success

[`ScreenerSetups`](#screenersetups).

### POST /api/review/setups

Make a rule setup

A new named setup: a copy of another (source), or a whole rules document (rules), with changes made to it. Rules that do not load are a 400 listing each problem with where it is; nothing is made. It is not used until activated.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`create_screener_setup`](mcp.md#create_screener_setup) |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `activate` | boolean | no |  | Use it at once (re-screens the candidate papers). |
| `changes` | array of object or null | no |  | Changes to make to the setup's rules instead of sending them whole: [{path, value}] or [{path, remove: true}]. A change's path is how differences() names a place: keys joined by dots (thresholds.full.fmri_full_min.value), [name] for the item of a list whose name is that (extraction.fields[TR].patterns, datasets[NSD (Natural Scenes Dataset)]), [3] for an item by its place from 0, and [+] at the end to append. {path, value} sets it; {path, remove: true} takes it out. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `description` | string | no | at most 2000 characters | What it is for. |
| `name` | string | yes | 1 to 80 characters | Its name, unique. |
| `rules` | object or null | no |  | A whole rules document to start from instead of a copy. |
| `source` | string | no | default `default` | The setup to copy (default "default"). Ignored when rules are sent. |

**Reply 201**: Success

[`ScreenerSetup`](#screenersetup).

### GET /api/review/setups/{setup}

One rule setup

A setup's whole rules -- every word list, threshold, extraction field and dataset -- with config/review.yaml's defaults beside them and the paths where they differ.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`get_screener_setup`](mcp.md#get_screener_setup) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `setup` | path | string | yes | 1 to 64 characters | The setup's id, from list_screener_setups ("default" is config/review.yaml). |

**Reply 200**: Success

[`ScreenerSetup`](#screenersetup).

### POST /api/review/setups/{setup}

Save a rule setup

Changes a setup's rules (whole, or by changes), name or description. A pattern that does not compile, or a missing or wrong-typed value, is a 400 listing each problem with where it is; nothing is saved. Saving the setup in use re-screens the candidate papers one at a time; saving another re-screens nothing.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`save_screener_setup`](mcp.md#save_screener_setup) |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `setup` | path | string | yes | 1 to 64 characters | The setup's id, from list_screener_setups ("default" is config/review.yaml). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `base_signature` | string | no |  | The signature the setup had when read: if it has changed since, nothing is saved and the answer is a 409 with the current signature. |
| `changes` | array of object or null | no |  | Changes to make to the setup's rules instead of sending them whole: [{path, value}] or [{path, remove: true}]. A change's path is how differences() names a place: keys joined by dots (thresholds.full.fmri_full_min.value), [name] for the item of a list whose name is that (extraction.fields[TR].patterns, datasets[NSD (Natural Scenes Dataset)]), [3] for an item by its place from 0, and [+] at the end to append. {path, value} sets it; {path, remove: true} takes it out. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `description` | string or null | no | at most 2000 characters | A new description (not for the default). |
| `name` | string or null | no | at most 80 characters | A new name (not for the default). |
| `rules` | object or null | no |  | The whole rules document. |

**Reply 200**: Success

[`ScreenerSetup`](#screenersetup).

### POST /api/review/setups/{setup}/activate

Use a rule setup

Screens with this setup from now on. Each candidate paper takes the result it already has for this setup's rules when its text has not changed, and is re-screened in the background otherwise.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`use_screener_setup`](mcp.md#use_screener_setup) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `setup` | path | string | yes | 1 to 64 characters | The setup's id, from list_screener_setups ("default" is config/review.yaml). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`ScreenerSetup`](#screenersetup).

### POST /api/review/setups/{setup}/delete

Delete a rule setup

Deletes a setup for good. The default, and the setup in use, cannot be deleted.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`delete_screener_setup`](mcp.md#delete_screener_setup) |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `setup` | path | string | yes | 1 to 64 characters | The setup's id, from list_screener_setups ("default" is config/review.yaml). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`ScreenerSetups`](#screenersetups).

### GET /api/review/setups/{setup}/export

A rule setup as YAML

A setup's rules in config/review.yaml's shape: to keep, or to paste in as the new defaults.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | None, HTTP only: A file to download; get_screener_setup gives the same rules as JSON. |
| Errors | 400, 401, 403, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `setup` | path | string | yes | 1 to 64 characters | The setup's id, from list_screener_setups ("default" is config/review.yaml). |

**Reply 200**: Success

Text, as `application/yaml`.

### POST /api/review/setups/{setup}/reset

Reset the default rule setup

Drops the default setup's edits: config/review.yaml as it is. Only the default can be reset.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`reset_screener_setup`](mcp.md#reset_screener_setup) |
| Errors | 400, 401, 403, 404, 409, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `setup` | path | string | yes | 1 to 64 characters | The setup's id, from list_screener_setups ("default" is config/review.yaml). |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`ScreenerSetup`](#screenersetup).

### POST /api/review/test

Try the screener on one paper

Screens one library paper (key) or pasted text with the rules sent (unsaved), a setup, or the setup in use -- with changes made first, if sent -- and returns the verdict, why, and every extracted field with its quote. Nothing is stored.

|  |  |
|---|---|
| Who may call | browser session or API key, admins |
| MCP tool | [`test_screener`](mcp.md#test_screener) |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `abstract` | string | no |  |  |
| `changes` | array of object or null | no |  | Changes to make to the setup's rules instead of sending them whole: [{path, value}] or [{path, remove: true}]. A change's path is how differences() names a place: keys joined by dots (thresholds.full.fmri_full_min.value), [name] for the item of a list whose name is that (extraction.fields[TR].patterns, datasets[NSD (Natural Scenes Dataset)]), [3] for an item by its place from 0, and [+] at the end to append. {path, value} sets it; {path, remove: true} takes it out. |
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `key` | string | no |  | A paper to screen, by its key. |
| `mode` | string | no | one of `full`, `abstract`; default `full` |  |
| `rules` | object or null | no |  | Rules to test with, not saved. |
| `setup` | string | no |  | A setup to test with (when no rules are sent); none means the one in use. |
| `text` | string | no |  | Pasted text to screen as the paper's body (and methods). |
| `title` | string | no |  |  |

**Reply 200**: Success

[`ReviewTest`](#reviewtest).

## Summaries

| Method | Path | Summary | Who may call |
|---|---|---|---|
| POST | [`/api/summaries`](#post-apisummaries) | Summarise papers | browser session or API key, anyone signed in |
| POST | [`/api/summaries/cancel`](#post-apisummariescancel) | Empty the summaries queue | browser session or API key, anyone signed in |
| POST | [`/api/summaries/delete`](#post-apisummariesdelete) | Delete a summary | browser session or API key, anyone signed in |
| GET | [`/api/summaries/paper`](#get-apisummariespaper) | One paper's summaries | browser session or API key, anyone signed in |
| POST | [`/api/summaries/put`](#post-apisummariesput) | Put a summary back | browser session or API key, anyone signed in |
| GET | [`/api/summaries/rollup`](#get-apisummariesrollup) | One section's summaries as a table | browser session or API key, anyone signed in |
| GET | [`/api/summaries/rollup.xlsx`](#get-apisummariesrollupxlsx) | The rollup as a workbook | browser session or API key, anyone signed in |
| GET | [`/api/summaries/status`](#get-apisummariesstatus) | The summaries queue | browser session or API key, anyone signed in |

### POST /api/summaries

Summarise papers

Queue LLM summaries of these papers' sections. One call each, in the background, with config.yaml's llm: provider; each one costs money, so a section already summarised is skipped unless force. Progress arrives on the library stream as "summary" events.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`summarize_papers`](mcp.md#summarize_papers) |
| Errors | 400, 401, 403, 409, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `force` | boolean | no |  | Summarise again a section already summarised. |
| `keys` | array of string | yes |  | Paper keys, at most 2000. |
| `sections` | array of string | yes |  | Sections to summarise: all (the whole text), abstract, introduction, background, methods, results, conclusions or future. |

**Reply 202**: Success

[`SummariesQueued`](#summariesqueued).

### POST /api/summaries/cancel

Empty the summaries queue

Drop every queued summary; the one being written finishes.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`cancel_summaries`](mcp.md#cancel_summaries) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |

**Reply 200**: Success

[`SummariesQueued`](#summariesqueued).

### POST /api/summaries/delete

Delete a summary

Forget one paper's summary of one section.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`delete_summary`](mcp.md#delete_summary) |
| Errors | 400, 401, 403, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `key` | string | yes | at least 1 characters |  |
| `section` | string | yes | one of `all`, `abstract`, `introduction`, `background`, `methods`, `results`, `conclusions`, `future` |  |

**Reply 200**: Success

[`SummaryDeleted`](#summarydeleted).

### GET /api/summaries/paper

One paper's summaries

Every summary kept for a paper, and those queued or failed.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`get_paper_summaries`](mcp.md#get_paper_summaries) |
| Errors | 400, 401, 404, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `key` | query | string | no |  | The paper's key. |

**Reply 200**: Success

[`PaperSummaries`](#papersummaries).

### POST /api/summaries/put

Put a summary back

Undo a delete: the summary as it was.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: The page's undo; an agent asks for the summary again with summarize_papers. |
| Errors | 400, 401, 403, 404, 429, 503 |

**Request body**

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `csrf_token` | string | no |  | From GET /api/me. Browser sessions only. |
| `key` | string | yes | at least 1 characters |  |
| `section` | string | yes | one of `all`, `abstract`, `introduction`, `background`, `methods`, `results`, `conclusions`, `future` |  |
| `summary` | object | yes |  | {hashtags, summary, provider, model, at, by}: what delete answered. |

**Reply 200**: Success

[`SummaryDeleted`](#summarydeleted).

### GET /api/summaries/rollup

One section's summaries as a table

Every summary of a section: their subsection headers as columns, the hashtags and a histogram of them, and the extra keyword / regex columns config/rollup-extra-columns.yaml declares.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`summaries_rollup`](mcp.md#summaries_rollup) |
| Errors | 400, 401, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `section` | query | string | no | one of `all`, `abstract`, `introduction`, `background`, `methods`, `results`, `conclusions`, `future`; default `methods` | The section to roll up: all (the whole text), abstract, introduction, background, methods, results, conclusions or future. |

**Reply 200**: Success

[`SummariesRollup`](#summariesrollup).

### GET /api/summaries/rollup.xlsx

The rollup as a workbook

The rollup's Summaries sheet (a column per subsection and extra column) and its Hashtag counts.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | None, HTTP only: A file to download. |
| Errors | 400, 401, 429, 503 |

**Parameters**

| Name | In | Type | Required | Limits | Description |
|---|---|---|---|---|---|
| `section` | query | string | no | one of `all`, `abstract`, `introduction`, `background`, `methods`, `results`, `conclusions`, `future`; default `methods` | The section to roll up: all (the whole text), abstract, introduction, background, methods, results, conclusions or future. |

**Reply 200**: Success

Text, as `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`.

### GET /api/summaries/status

The summaries queue

Which language model writes the summaries, what is queued, and how many are kept per section.

|  |  |
|---|---|
| Who may call | browser session or API key, anyone signed in |
| MCP tool | [`summaries_status`](mcp.md#summaries_status) |
| Errors | 401, 429, 503 |

**Reply 200**: Success

[`SummariesStatus`](#summariesstatus).

## Schemas

The shapes the routes above refer to by name.

### APIKey

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `agent_key` | boolean | yes |  | A short-lived key another key made for itself (POST /api/keys/self/mint), usually an agent on MCP. |
| `created_at` | string (date-time) | yes |  |  |
| `created_by` | integer | no |  | The admin who made this key for its owner. Absent if the owner made it. |
| `created_by_name` | string | no |  |  |
| `display_name` | string | no |  | The key's owner. On the admin list only. |
| `expired` | boolean | yes |  |  |
| `expires_at` | string (date-time) | no |  |  |
| `id` | string | yes |  |  |
| `last_used_at` | string (date-time) | no |  |  |
| `live` | boolean | yes |  |  |
| `may_mint_keys` | boolean | yes |  | Whether this key may make keys for other accounts. Only the owner, or an instance admin on their own key, switches it on. |
| `may_sign_in` | boolean | yes |  | Whether this key may make a login link for its own account. |
| `minted_by_key` | string | yes |  | The key that made this one, or empty. Revoking that key revokes this one. |
| `name` | string | yes |  |  |
| `revoked` | boolean | yes |  |  |
| `revoked_at` | string (date-time) | no |  |  |
| `role` | string | yes | one of `admin`, `user`, `viewer` |  |
| `user_id` | integer | yes |  |  |

### AgentKey

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `agent_key` | boolean | yes |  | A short-lived key another key made for itself (POST /api/keys/self/mint), usually an agent on MCP. |
| `api_doc_url` | string | no |  | The API reference as Markdown; read it with the same Authorization header. |
| `base_url` | string | yes |  | This server's address. Every route in the API reference is under it. |
| `created_at` | string (date-time) | yes |  |  |
| `created_by` | integer | no |  | The admin who made this key for its owner. Absent if the owner made it. |
| `created_by_name` | string | no |  |  |
| `credential` | string | yes |  | Shown in this response only, and never recoverable. |
| `display_name` | string | no |  | The key's owner. On the admin list only. |
| `expired` | boolean | yes |  |  |
| `expires_at` | string (date-time) | no |  |  |
| `id` | string | yes |  |  |
| `last_used_at` | string (date-time) | no |  |  |
| `live` | boolean | yes |  |  |
| `may_mint_keys` | boolean | yes |  | Whether this key may make keys for other accounts. Only the owner, or an instance admin on their own key, switches it on. |
| `may_sign_in` | boolean | yes |  | Whether this key may make a login link for its own account. |
| `minted_by_key` | string | yes |  | The key that made this one, or empty. Revoking that key revokes this one. |
| `name` | string | yes |  |  |
| `revoke_url` | string | yes |  | POST here with the new key, body {}, to revoke it when the job is done. |
| `revoked` | boolean | yes |  |  |
| `revoked_at` | string (date-time) | no |  |  |
| `role` | string | yes | one of `admin`, `user`, `viewer` |  |
| `usage` | string | yes |  |  |
| `user_id` | integer | yes |  |  |

### BulkReply

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `done` | integer | yes |  | How many items worked. |
| `failed` | integer | yes |  | How many did not. |
| `results` | array of [`BulkResult`](#bulkresult) | yes |  | One per item, in the order they were sent. |

### BulkResult

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `error` | string | no |  | When it failed: the route's words for why. |
| `index` | integer | yes |  | The item's place in items, from 0. |
| `ok` | boolean | yes |  |  |
| `reply` | object | no |  | When it worked: the route's own reply, if it has one. |
| `request_id` | string | no |  | On a 5xx: the reference that finds this failure in the log. |
| `status` | integer | no |  | When it failed: the status the route would have answered. |

### CrawlResult

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `run` | object or null | yes |  | The run's settings and counts, null when it never ran. |
| `total` | integer | yes |  |  |
| `works` | array of object | yes |  | wid, doi, title, journal, year, cited_by, oa_pdf, authors, score, hits (terms matched), links (times reached), depth, from / from_title / from_key (the work it was reached from, and its library key when a seed), how (cites / cited by), in_library (it has been added since). |

### CrawlStatus

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `defaults` | object | yes |  | The crawl's default settings. |
| `runs` | array of object | yes |  | Each saved search's last crawl: settings, terms, seeds, visited, novel, api_used, errors, when. |
| `status` | object | yes |  | running, search_id, search, visited, novel, api_used, max_visits, started_at / finished_at, error. |

### Error

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `code` | string | no | one of `not_authenticated`, `not_admin`, `view_only`, `session_only`, `owner_required`, `owner_protected`, `key_minting_off`, `service_account`, `not_found`, `invalid`, `conflict`, `rate_limited`, `forbidden`, `bad_bundle`, `format_unsupported`, `app_mismatch`, `unknown_part`, `too_large`, `maintenance` | On a 4xx: why, for a program to branch on (error is for a person). The list is closed. |
| `error` | string | yes |  |  |
| `field` | string | no |  | On a 400 about one field: its name. |
| `request_id` | string | no |  | On a 5xx: the reference that finds this failure in the log. |

### IPNames

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `names` | array of object | yes |  |  |
| `names[].created_at` | string (date-time) | yes |  |  |
| `names[].name` | string | yes |  |  |
| `names[].target` | string | yes |  |  |

### ImportPdfReply

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `done` | boolean | yes |  | The whole file arrived and is queued. |
| `received` | integer | yes |  |  |

### ImportRow

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `doi` | string | yes |  |  |
| `id` | string | yes |  |  |
| `input` | string | yes |  | The URL, DOI or arXiv id sent, or the PDF's file name. |
| `key` | string | yes |  | The library paper's key: the one added, or the one already there. |
| `kind` | string | yes |  | "url" or "pdf". |
| `message` | string | yes |  |  |
| `state` | string | yes |  | "queued", "working", "added" (with its PDF), "metadata" (stored, no PDF found), "exists" (already in the library), "login" (stored, but its PDF is behind your proxy's sign-in: it is fetched by itself after you sign in again), "failed" or "cancelled". |
| `title` | string | yes |  |  |
| `via` | string | yes |  | Where the PDF came from: "IEEE", "IEEE (proxy)", "arXiv", "open access", "proxy", "publisher", "browser (...)" or "upload". Empty when none. |

### ImportStatus

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `chunk_bytes` | integer | yes |  | How long each piece of a PDF sent to POST /api/import/pdf must be, all but the last. |
| `counts` | map of integer | yes |  | Rows by state. |
| `finished_at` | number | yes |  | Unix seconds. 0 while it runs. |
| `id` | string | yes |  | The job's id. Empty when you have none. |
| `proxy` | boolean | yes |  | Whether your library proxy has a cookie to fetch with (POST /api/account/proxy). It may have run out: see proxy_state. |
| `proxy_message` | string | yes |  | What to do about the proxy session. Empty when nothing is needed. |
| `proxy_state` | string | yes |  | Your library proxy session: "ok", "ended" (a person must sign in again), "unknown" (not checked yet) or "none" (no cookie saved). |
| `rows` | array of [`ImportRow`](#importrow) | yes |  |  |
| `running` | boolean | yes |  |  |
| `started_at` | number | yes |  |  |
| `waiting` | integer | yes |  | Papers whose PDF is fetched once you sign in to your proxy again. |

### IngestFileReply

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `done` | boolean | yes |  | The whole file arrived and is stored. |
| `received` | integer | yes |  | Bytes of the file the library holds so far. |

### IngestItemsReply

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `failed` | integer | yes |  |  |
| `results` | array of [`IngestResult`](#ingestresult) | yes |  | One per record: collections first, then items, each parent before its children. |
| `stored` | integer | yes |  |  |

### IngestResult

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `changed` | boolean | yes |  | false when the library already had exactly this. |
| `error` | string | yes |  | Why it was not stored. Empty when ok. |
| `key` | string | yes |  |  |
| `kind` | string | yes |  | "item" or "collection". |
| `ok` | boolean | yes |  |  |

### IngestTarget

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `chunk_bytes` | integer | yes |  | How long each piece of a file sent to POST /api/ingest/file must be, all but the last. |
| `kind` | string | yes |  | "own": your own library (the Account screen). "server": the server's library. Empty when writable is false. |
| `reason` | string | yes |  | Why papers cannot be stored. Empty when they can. |
| `writable` | boolean | yes |  | Whether papers you send can be stored. false: reason says why. |

### Instance

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `accounts` | integer or null | yes |  | Accounts in the instance, its owner seat left out. null when it is not active. |
| `archived_at` | string (date-time) or null | yes |  |  |
| `auth_overrides` | object | yes |  |  |
| `auth_overrides.api_keys_off` | boolean | no |  |  |
| `auth_overrides.invite_links_off` | boolean | no |  |  |
| `auth_overrides.passwords_off` | boolean | no |  |  |
| `created_at` | string (date-time) | yes |  |  |
| `iid` | string | yes |  |  |
| `limits` | object | yes |  |  |
| `limits.max_accounts` | integer | yes | at least 0 | Accounts allowed. 0 uses the server's default. |
| `limits.requests_per_minute` | integer | yes | at least 0 | Requests per minute. 0 uses the server's default. |
| `limits.storage_bytes` | integer | yes | at least 0 | File bytes allowed. 0 uses the server's default. |
| `name` | string | yes |  |  |
| `status` | string | yes |  |  |

### InviteLink

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `created_by` | integer | yes |  |  |
| `created_by_name` | string | no |  |  |
| `expires_at` | string (date-time) | yes |  |  |
| `id` | string | yes |  |  |
| `label` | string | yes |  |  |
| `live` | boolean | yes |  |  |
| `max_uses` | integer | yes |  |  |
| `remaining` | integer | yes |  |  |
| `revoked` | boolean | yes |  |  |
| `role` | string | yes | one of `user`, `viewer` | The role each person who joins gets. |
| `used` | integer | yes |  |  |

### Job

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `interrupted` | boolean | yes |  |  |
| `interval_seconds` | integer | yes |  |  |
| `last_error` | string | no |  |  |
| `last_finished` | string (date-time) | no |  |  |
| `last_note` | string | no |  |  |
| `last_ok` | boolean or null | no |  |  |
| `last_started` | string (date-time) | no |  |  |
| `name` | string | yes |  |  |
| `next_due` | string (date-time) | yes |  |  |
| `running` | boolean | yes |  |  |
| `runs` | integer | yes |  |  |

### Joined

One of these:

1. An object:

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `display_name` | string | yes |  |  |
| `ok` | boolean | yes |  |  |

2. An object:

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `challenge` | string | yes |  |  |
| `two_factor` | boolean | yes |  |  |

### LibraryCollection

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `key` | string | yes |  |  |
| `name` | string | yes |  |  |
| `parent` | string | yes |  | The parent collection's key. Empty at the top. |

### LibraryImportStatus

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `chunk_bytes` | integer | yes |  | How long each piece sent to POST /api/library/import/file must be, all but the last. |
| `error` | string | yes |  | Why it failed. Empty when it did not. |
| `progress` | string | yes |  | What the check or import is doing now. |
| `received` | integer | yes |  | Bytes of it uploaded so far. |
| `report` | object | yes |  | The check's or the import's counts: format (rdf, bib or ris), papers, new, updated, unchanged, matched_by {prma_key, doi, title}, notes_new, attachments_new, files_new, bytes_new, links_new, collections_new, missing_files, skipped, applied. |
| `size` | integer | yes |  | The .zip's size in bytes, once its upload started. |
| `state` | string | yes |  | idle, uploading, uploaded, checking, checked, importing, done or failed. |

### LibraryTransfer

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `collections` | array of [`LibraryCollection`](#librarycollection) | yes |  | The collections of the library you read, parents first. |
| `exportable` | boolean | yes |  | Whether the library you read can be exported (it is kept on this server). |
| `importable` | boolean | yes |  | Whether you can import into the library you write to. |
| `reason` | string | yes |  | Why importing cannot be done. Empty when it can. |

### LogDay

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `date` | string | yes |  |  |
| `entries` | array of object | yes |  |  |
| `next` | integer or null | yes |  |  |

### LogDays

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `days` | array of object | yes |  |  |
| `dropped` | integer | yes |  |  |
| `settings` | object or null | yes |  | config.yaml's logs settings, for the owner only; null for an instance admin. |
| `total_bytes` | integer | yes |  |  |

### LoginLink

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `created_at` | string (date-time) | yes |  |  |
| `expires_at` | string (date-time) or null | yes |  | null when it never expires. |
| `last_used_at` | string (date-time) or null | yes |  |  |
| `max_uses` | integer | yes |  | Sign-ins it allows. 0 when unlimited. |
| `unlimited` | boolean | yes |  |  |
| `uses` | integer | yes |  | Sign-ins so far. |

### Maintenance

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `code` | string | yes | one of `maintenance` |  |
| `error` | string | yes |  |  |
| `maintenance` | string | yes | one of `read_only`, `full` |  |

### Me

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `account_role` | string | yes | one of `instance_admin`, `admin`, `user`, `viewer` |  |
| `announcement` | string | yes |  | server.announcement. Empty when there is none. |
| `api_doc_url` | string | yes |  | Where to read the API reference as a page for people: config/api.md in app.repo, or /docs/api when there is no repo. |
| `api_key_id` | string | no |  | API keys only. |
| `api_key_name` | string | no |  | API keys only. |
| `api_keys_enabled` | boolean | yes |  |  |
| `auth` | string | yes |  |  |
| `authenticated` | boolean | yes |  |  |
| `capabilities` | array of string | yes |  | The optional parts of that contract this app has on now: viewer_role, account_expiry, key_minting, invite_links, key_sign_in, service_accounts, key_grants, error_codes, key_rotation, admin_sessions, owner_sign_in, user_theme, instances, instance_admin_sign_in, user_data_copy, view_links, user_data_mirror, account_transfer, account_move. |
| `contract` | integer | yes |  | Which version of the portal contract this app speaks: the Portal contract section of the webserver skills' SKILL.md. |
| `csrf_token` | string | no |  | Browser sessions only. |
| `description` | string | yes |  | app.description. Empty when there is none. |
| `display_name` | string | yes |  |  |
| `has_pin` | boolean | yes |  |  |
| `id` | integer | yes |  |  |
| `instance` | object or null | no |  | The instance this credential belongs to. Absent in control. |
| `instance.id` | string | yes |  |  |
| `instance.name` | string | no |  | The owner's name for it: for the owner only. |
| `invite_links_enabled` | boolean | yes |  | Whether invite links are on. |
| `is_owner` | boolean | yes |  |  |
| `key` | [`MeKey`](#mekey) | no |  | API keys only: what this key may do. |
| `kind` | string | yes | one of `person`, `service`, `owner` | person, or service for an account that only has API keys and is never signed into (ProjectPortal's own). |
| `library` | [`MyLibrary`](#mylibrary) | yes |  | Which library you read: your own ZoteroWebDAV server or the server's (see POST /api/account/library). |
| `login_link` | [`LoginLink`](#loginlink) or null | yes |  | Your own live login link, or null. |
| `logs_enabled` | boolean | yes |  |  |
| `logs_ui_clicks` | boolean | yes |  |  |
| `maintenance` | string | yes | one of `none`, `read_only`, `full` |  |
| `may_mint_keys` | boolean | no |  | API keys only: whether this key may make keys for other accounts. |
| `mcp_doc_url` | string | yes |  | Where to read the MCP tools as a page for people: config/mcp.md in app.repo, or /docs/mcp when there is no repo. |
| `mcp_enabled` | boolean | yes |  | server.mcp: whether POST /mcp answers. |
| `mcp_url` | string | yes |  | Where to read the MCP reference: config/mcp.json in app.repo, or /api/mcp.json when there is no repo. Only with server.mcp on. |
| `openapi_url` | string | yes |  | Where to read this API's reference: config/api.json in app.repo, or /api/api.json when there is no repo. |
| `owner` | boolean | yes |  | Whether this is the owner's account: the same as is_owner, under portal contract v3's name. |
| `proxy` | [`MyProxy`](#myproxy) | yes |  | Your library proxy, for fetching papers on the Import screen (see POST /api/account/proxy). |
| `repo` | string | yes |  | app.repo without a trailing / or .git: where the source lives. Empty when it is not set. |
| `role` | string | yes | one of `instance_admin`, `admin`, `user`, `viewer` | The effective role: never higher than an API key's own. A viewer may read, and change nothing. |
| `scope` | string | yes |  | c for the owner's control session, else the id of the instance this credential belongs to. |
| `shortcuts` | map of string | yes |  | The keyboard shortcuts you changed, by action. Mod is Cmd on a Mac and Ctrl elsewhere. |
| `show_about` | boolean | yes |  | app.show_about: whether the menu has About. |
| `sidebar_folds` | array of string | yes |  | The screens that fold the sidebar away when you scroll down them (see POST /api/account/sidebar-folds). |
| `skill` | string | no |  | The webserver skill this app was scaffolded from (go-webserver or python-webserver), from its .skill-origin.yaml. Absent when that is not known. |
| `skill_commit` | string | no |  | The skill's commit this app was scaffolded from or last upgraded to, from its .skill-origin.yaml. Absent when that is not known. |
| `tag_colors` | string | yes |  | Where your tag colours come from: wsu or theme (see POST /api/account/tag-colors). |
| `theme_id` | string | yes |  | The theme you use. Empty: the first. |
| `themes` | array of [`Theme`](#theme) or null | yes |  | Your themes (see the Theme schema): your own list, else the app's defaults, else null for the built-in ones. |
| `themes_builtins` | integer | yes |  | Which built-in themes that list has seen (see builtins on POST /api/account/themes). |
| `themes_custom` | boolean | yes |  | Whether you have your own list rather than following the defaults. |
| `two_factor` | boolean | yes |  |  |
| `two_factor_enabled` | boolean | yes |  |  |
| `version` | string | yes |  | The running build. dev when none was stamped. |
| `viewing` | object or null | no |  | Only for a browser opened through a view link: this account is being shown read-only to whoever holds the link. |
| `viewing.label` | string | yes |  |  |
| `viewing.link_id` | string | yes |  |  |
| `viewing.show_banner` | boolean | yes |  |  |

### MeKey

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `expires_at` | string (date-time) | no |  | When the key stops working. Absent when it never does. |
| `id` | string | yes |  |  |
| `may_mint_keys` | boolean | yes |  | Whether this key may make keys for other accounts. |
| `may_sign_in` | boolean | yes |  | Whether this key may make a login link for its own account. |
| `name` | string | yes |  |  |
| `role` | string | yes | one of `admin`, `user`, `viewer` | The key's own role. The role it acts with is the lower of this and the account's. |

### Member

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `display_name` | string | yes |  |  |
| `id` | integer | yes |  |  |

### MendReport

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ambiguous` | integer | yes |  |  |
| `dated` | integer | yes |  |  |
| `local` | integer | yes |  |  |
| `moves` | integer | yes |  |  |
| `paired` | integer | yes |  |  |
| `rekeyed` | integer | yes |  |  |
| `sent` | object or null | no |  |  |
| `server` | integer | yes |  |  |
| `twins` | integer | yes |  |  |
| `unpaired_local` | integer | yes |  |  |
| `unpaired_server` | integer | yes |  |  |

### MendeleyConflict

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `at` | number | no |  | When the conflict was found, in Unix seconds. |
| `doc_id` | string | yes |  | The Mendeley document id. |
| `fields` | map of object | no |  | By field name: {here, there}, the two values. A value is a string, a list of strings (tags) or a list of [type, first, last] (creators). |
| `key` | string | no |  | The paper's key here. |
| `title` | string | no |  |  |

### MendeleyConflicts

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `conflicts` | array of [`MendeleyConflict`](#mendeleyconflict) | no |  |  |

### MendeleyConnect

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `url` | string | yes |  | Mendeley's consent page: open it in this browser tab. |

### MendeleyPreview

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `approved` | boolean | no |  |  |
| `at` | number | yes |  | When the preview started, in Unix seconds. |
| `auto` | boolean | no |  |  |
| `collections` | array of map of string | no |  | Your library's collections to choose from: key, path. |
| `error` | string | no |  |  |
| `folders` | array of object | no |  | Mendeley's folders, parents before children: id, name, parent (a folder id or empty), papers, choice (the saved one: a collection key, "new", "skip", or empty) and suggested (what an empty choice does: a collection key or "new"). |
| `future_since` | string | no |  | For "future": the time (UTC, ISO 8601) from which papers added to Mendeley come; empty until that choice is imported. |
| `ok` | boolean | yes |  |  |
| `papers` | string | no | default `all` | The account's saved choice of papers: all, have, missing, future or none. |
| `report` | object | no |  | The preview's counts, as if every paper were wanted. |
| `rows` | array of object | no |  | One per Mendeley document: id, title, authors, year; kind (new: not in your library; existing: already in it; mendeley: brought by an earlier import; duplicate: another copy of a paper in Mendeley; deleted: imported once, since deleted here); action (add, fill, same, duplicate, none); key and matched (the paper here); fields (those an import fills); notes, pdfs, highlights (how many it brings); folders (Mendeley folder ids). |
| `unticked` | array of string | no |  | Mendeley document ids left out by hand, saved with the last import. |

### MendeleyPushPreview

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `approved` | boolean | no |  |  |
| `at` | number | yes |  | When the push preview started, in Unix seconds. |
| `error` | string | no |  |  |
| `ok` | boolean | yes |  |  |
| `report` | object | no |  | The counts: pushed_new, pushed_updated, pushed_notes, pushed_files, pushed_highlights, pushed_folders, pushed_filed, trashed_there, restored_there, trashed_here, restored_here, conflicts, push_held, push_failed, push_skipped_by_you, push_errors. |
| `rows` | array of object | no |  | One per paper: key, title, authors, year, doc_id (Mendeley document id, empty if none yet); action (create, update, held, skipped, failed, conflict or empty); fields (those pushed); notes, pdfs, highlights, folders (how many); trash (trash, restore or empty). |
| `seconds` | number | no |  | How long it took. |
| `unticked` | array of string | no |  | Paper keys left out of the push by hand, saved with the approval. |

### MendeleyResolve

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `conflict_count` | integer | no |  | How many papers still wait for a choice. |
| `error` | string | no |  | Why it was not settled. Empty when ok. |
| `ok` | boolean | yes |  |  |

### Mirror

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `created_at` | string (date-time) | yes |  |  |
| `created_by` | integer | yes |  |  |
| `from_user_id` | integer | yes |  |  |
| `id` | integer | yes |  |  |
| `last_error` | string | yes |  |  |
| `last_report` | array of [`MirrorPart`](#mirrorpart) | yes |  |  |
| `last_sync_at` | string (date-time) or null | yes |  |  |
| `not_mirrored` | array of [`UserDataNotCopied`](#userdatanotcopied) | yes |  |  |
| `on_name_clash` | string | yes |  |  |
| `to_user_id` | integer | yes |  |  |
| `two_way` | boolean | yes |  |  |

### MirrorPart

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `conflicts` | integer | yes |  | Two-way: records changed on both sides; the later change won. |
| `copied` | integer | yes |  | New records copied to the other side. |
| `deleted` | integer | yes |  | Copies deleted because their record was. |
| `name` | string | yes |  |  |
| `skipped` | integer | yes |  | Records left out: a name clash under skip, or one the part could not copy now. |
| `updated` | integer | yes |  | Copies brought up to date. |

### MyLibrary

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `error` | string | yes |  | Why the last look at your library failed. Empty when it did not. |
| `key_set` | boolean | yes |  | Whether an API key is stored. The key itself is never sent back. |
| `last_sync` | number | yes |  | When your library was last read, in Unix seconds. 0: not yet. |
| `name` | string | yes |  | The WebDAV library read on that server. Empty: your default one. |
| `native` | boolean | no |  | Whether your own library is kept on this server (own is true too, url empty). |
| `own` | boolean | yes |  | Whether you read your own ZoteroWebDAV server. false: the server's library. |
| `papers` | integer | yes |  |  |
| `ready` | boolean | yes |  |  |
| `server_allowed` | boolean | no | default `true` | Whether you may read the server's library (library.users_read_server; always for the owner and admins). false: until you connect your own, you see no papers. |
| `server_source` | string | no |  | Where the server's library comes from (library.source): none, local, remote or native. |
| `url` | string | yes |  | Your server's address. Empty when own is false. |

### MyMendeley

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `approved` | boolean | no |  | Whether an import was asked for after a preview. Until then nothing is imported. |
| `auto` | boolean | no |  | Whether the account syncs by itself every hour (once approved). |
| `configured` | boolean | yes |  | Whether this server has a Mendeley app set up (config.yaml mendeley:). false: nothing can be connected. |
| `conflict_count` | integer | no |  | How many papers wait for a choice (edited on both sides). |
| `connected` | boolean | yes |  |  |
| `future_since` | string | no |  | For "future": the time (UTC, ISO 8601) from which papers added to Mendeley come. |
| `last_at` | number | no |  | When the last sync started, in Unix seconds. 0: none yet. |
| `last_error` | string | no |  |  |
| `last_ok` | boolean | no |  |  |
| `last_report` | object | no |  | The last sync's counts: papers, new, updated, unchanged, notes_new, files_new, annotations_new, collections_new, deleted_upstream, not_added, left_alone, skipped_by_you ... |
| `name` | string | yes |  | The connected Mendeley account's display name. Empty when none is. |
| `needs_connect` | boolean | no |  | true when Mendeley no longer accepts the stored sign-in: connect again. |
| `papers` | string | no | default `all` | Which papers a sync brings: "all", "have" (only papers already in your library), "missing" (only papers not in it yet), "future" (only papers added to Mendeley since future_since) or "none". |
| `preview_at` | number | no |  | When the last preview started, in Unix seconds. 0: none kept. |
| `preview_counts` | map of integer | no |  | The kept preview's papers by kind: new, existing, mendeley, duplicate, deleted. |
| `preview_error` | string | no |  |  |
| `preview_ok` | boolean | no |  |  |
| `push` | boolean | no |  | Whether two-way sync is switched on: changes made here go to Mendeley too. It only pushes once push_approved is true as well. |
| `push_approved` | boolean | no |  | Whether the first push was looked at and approved. |
| `push_conflicts` | string | no | default `hold` | A paper edited on both sides: "hold" (wait for your choice), "prma" (this server wins), "mendeley" (Mendeley wins) or "merge" (hold only the fields changed on both). |
| `push_deletions` | string | no | default `both` | A paper trashed on one side: "both" (trash it on the other too), "never" or "to_mendeley" (a trash here goes to Mendeley's trash; nothing comes back). |
| `push_preview_at` | number | no |  | When the last push preview started, in Unix seconds. 0: none kept. |
| `push_preview_counts` | map of integer | no |  | The kept push preview's counts: pushed_new, pushed_updated, conflicts, push_held, push_failed ... |
| `push_preview_error` | string | no |  |  |
| `push_preview_ok` | boolean | no |  |  |
| `push_scope` | string | no | default `linked_new` | Which papers are pushed: "linked_new" (papers linked to Mendeley, plus papers added here from push_since), "linked" (only papers linked to Mendeley) or "all". |
| `push_since` | string | no |  | The time (UTC, ISO 8601) the first push was approved; papers added here from then on count as new. Empty before that. |
| `running` | string | no |  | What a sync running now is doing. Empty when none runs. |
| `running_kind` | string | no |  | "preview" or "sync" while one runs, else empty. |

### MyProxy

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `cookie_set` | boolean | yes |  | Whether a session cookie is stored. The cookie itself is never sent back. |
| `cookie_set_at` | string | yes |  | When the cookie was stored (ISO 8601). Empty when none is. |
| `login` | string | yes |  | The login prefix: your own, else one made from the server's proxy link. Empty: none. |
| `own_login` | boolean | yes |  | Whether login is one you set, rather than the server's. |
| `sign_in_url` | string | yes |  | Where to sign in to the proxy. Empty with no proxy. |
| `state` | string | yes |  | The session, when last checked: "ok", "ended" (sign in again), "unknown" (not checked yet) or "none" (no cookie). |
| `suffix` | string | yes |  | The proxy's domain, from the login prefix. |
| `waiting` | integer | yes |  | Papers whose PDF is fetched once you sign in again. |

### NewAPIKey

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `agent_key` | boolean | yes |  | A short-lived key another key made for itself (POST /api/keys/self/mint), usually an agent on MCP. |
| `created_at` | string (date-time) | yes |  |  |
| `created_by` | integer | no |  | The admin who made this key for its owner. Absent if the owner made it. |
| `created_by_name` | string | no |  |  |
| `credential` | string | yes |  | Shown in this response only, and never recoverable. |
| `display_name` | string | no |  | The key's owner. On the admin list only. |
| `expired` | boolean | yes |  |  |
| `expires_at` | string (date-time) | no |  |  |
| `id` | string | yes |  |  |
| `last_used_at` | string (date-time) | no |  |  |
| `live` | boolean | yes |  |  |
| `may_mint_keys` | boolean | yes |  | Whether this key may make keys for other accounts. Only the owner, or an instance admin on their own key, switches it on. |
| `may_sign_in` | boolean | yes |  | Whether this key may make a login link for its own account. |
| `minted_by_key` | string | yes |  | The key that made this one, or empty. Revoking that key revokes this one. |
| `name` | string | yes |  |  |
| `revoked` | boolean | yes |  |  |
| `revoked_at` | string (date-time) | no |  |  |
| `role` | string | yes | one of `admin`, `user`, `viewer` |  |
| `user_id` | integer | yes |  |  |

### PaperSummaries

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `summaries` | map of object | yes |  | By section: hashtags, summary (Markdown), provider, model, at, by, cut (the text was too long and was cut), and state (done, queued, running, failed) with error. |

### PortalAccount

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `display_name` | string | yes |  |  |
| `id` | integer | yes |  |  |
| `keys` | array of [`APIKey`](#apikey) | yes |  | Its live keys, newest first. |
| `signs_in_owner` | boolean | yes |  | Whether it may sign you, the owner, in (owner_sign_in). |

### PromoteReply

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `imported` | integer | yes |  |  |
| `results` | array of [`PromoteResult`](#promoteresult) | yes |  |  |

### PromoteResult

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `key` | string | yes |  |  |
| `message` | string | yes |  |  |
| `state` | string | yes |  | "imported", "exists" (already in your library) or "failed". |
| `title` | string | yes |  |  |

### ProxyCookieSync

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `changed` | boolean | yes |  | false when the stored cookie was already exactly this, or when the proxy did not let this one in, so the stored one was kept. |
| `ok` | boolean | yes |  |  |

### ProxyStatus

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `checked_at` | number | yes |  | When the proxy was last asked, in Unix seconds. 0: never. |
| `message` | string | yes |  | What to tell the account's owner. Empty when nothing is needed. |
| `proxy` | string | yes |  | The proxy's domain. Empty when none is set. |
| `sign_in_url` | string | yes |  | Where the account's owner signs in. Empty with no proxy. |
| `state` | string | yes | one of `ok`, `ended`, `unknown`, `none` | "ok": signed in, so paywalled PDFs are fetched. "ended": a person must sign in again. "unknown": the proxy could not be reached. "none": no session is saved. |
| `waiting` | integer | yes |  | Papers saved without their PDF, which is fetched after the next sign-in. |

### ProxyTest

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `message` | string | yes |  |  |
| `state` | string | yes | one of `ok`, `login`, `failed` | "ok": a paywalled paper opened through your proxy. "login": the proxy asked you to sign in, so the cookie has run out or is tied to your browser. "failed": see message. |

### PruneResult

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `bytes_after` | integer | yes |  |  |
| `bytes_before` | integer | yes |  |  |
| `compressed` | integer | yes |  |  |
| `deleted` | integer | yes |  |  |

### ResearchLogCheck

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `extracted` | integer | yes |  | Paper blocks found. |
| `lines` | integer | yes |  |  |
| `missing` | integer | no |  |  |
| `papers` | array of object | yes |  | Each paper: title, line, date (the heading above it), url, doi, occurrences (lines), mentions, and when checked: found ("doi", "title" or "" for missing), recovered (its DOI is not in the library but its title is), key. |
| `recovered` | integer | no |  |  |
| `report` | string | no |  | The Markdown report, as the old command wrote it. |
| `source` | string | yes |  |  |
| `unique` | integer | yes |  | After merging repeats by title. |

### ReviewCheck

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `problems` | array of map of string | yes |  | Each problem: path (where it is) and message. Empty: the rules load. |
| `rescreen` | integer | yes |  | Papers using these rules would re-screen (or take a kept result for). |
| `signature` | string | yes |  | The rules' signature; the same as the one in use means using them changes nothing. |

### ReviewLibrary

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `consensus` | array of object | yes |  | The dataset consensus: dataset, parameter, value, n, others, sources. |
| `counts` | map of integer | yes |  | included, borderline, excluded, waiting, failed, stale (screened under other rules). |
| `criteria` | array of string | yes |  |  |
| `criteria_abstract` | array of string | yes |  |  |
| `fields` | array of map of string | yes |  | The extraction fields in order: name, group. |
| `papers` | array of object | yes |  | Every candidate paper (on a list or with a picked figure): key, title, year, doi, journal, added, pubdate, cites, lists, tiers, figs, code_n, and state (included, borderline, excluded, waiting, failed). A screened paper adds current (screened under the rules in use), reason_code, reason, task, priority, attention_role, model_name, curated, datasets, notes; an excluded paper why (the tests it failed: test, detail), any other fields: {name: {value, source (auto, curated, dataset), alts, from_dataset, dataset_papers, note}} with only the fields the paper states. A field left out means the paper does not say. get_review gives one paper's quotes. |
| `problem` | string | yes |  |  |
| `reasons` | map of string | yes |  |  |
| `setup` | string | yes |  |  |
| `signature` | string | yes |  |  |
| `tasks` | array of object | yes |  |  |
| `unclassified_priority` | integer | yes |  |  |

### ReviewMissing

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `calibration` | object | yes |  | The abstract screen measured against the library's full-text verdicts: recall (found of total included), precision (agreed of passed), measured_over, configured_precision (shown while nothing can be measured), caveat. |
| `counts` | map of integer | yes |  | included, near_misses, excluded (near misses among them), no_abstract. |
| `criteria` | array of string | yes |  |  |
| `filling` | map of integer | yes |  | filled of papers: library papers whose OpenAlex network (and so their works' abstracts) is in the pool so far. Below papers, works are still arriving and many read as having no abstract. |
| `near_misses` | array of object | yes |  | Works failing exactly one criterion: the same, with near_miss and miss_label. |
| `papers` | array of object | yes |  | The works screened in, nearest your library first (at most 4000): wid, doi, title, journal, year, pubdate, cited_by, oa_pdf, authors, n_authors, lib_cites (your papers citing it), cites_lib (your papers it cites), conn, task, priority, model_name, datasets, attention_role. |
| `papers_cut` | integer | yes |  | Included works past the cap, not sent. |
| `progress` | map of integer | yes |  | screened (under the rules in use) of total works in the pool. |
| `reasons` | map of integer | yes |  | The excluded, tallied by reason code. |
| `signature` | string | yes |  |  |
| `skipped` | integer | yes |  |  |

### ReviewMissingWork

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `review` | object | yes |  | As get_review, from the abstract alone, with the abstract. |
| `wid` | string | yes |  |  |

### ReviewOverrides

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `overrides` | map of map of string | yes |  | Paper key (or DOI) -> {field: value}. |

### ReviewPaper

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `key` | string | yes |  |  |
| `review` | object | yes |  | verdict (include, borderline, reason, task_category, priority, attention_role, why, task_evidence, attention_evidence), fields: {name: {group, value, values (most-stated first), counts, evidence (the sentences each value came from), source}}, datasets, model_name, curated, override, current. |

### ReviewProgress

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `in_use` | string | yes |  |  |
| `progress` | object | yes |  |  |
| `signature` | string | yes |  |  |

### ReviewTest

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `elapsed_ms` | integer | yes |  |  |
| `paper` | object | yes |  |  |
| `result` | object | yes |  | The review as the screens would show it: verdict with its why, fields with quotes. |
| `saved` | object or null | yes |  | The same paper under the setup in use, when testing other rules on a paper. |

### Revoked

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `api_keys` | integer | yes |  |  |
| `login_links` | integer | yes |  |  |
| `sessions` | integer | yes |  |  |

### RotatedKey

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `credential` | string | yes |  | The key's new credential, shown in this response only. The old one stopped working. |

### SavedSearch

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `search` | object | yes |  |  |

### SavedSearchRun

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `library` | array of object | yes |  | Library papers matched, newest first: key, title, doi, year, journal, authors, added, tags. |
| `library_groups` | map of integer | yes |  | How many library papers each group matches on its own. |
| `library_total` | integer | yes |  |  |
| `missing` | array of object | yes |  | Missing works matched, by connections: wid, doi, title, journal, year, cited_by, oa_pdf, authors, conn. |
| `missing_groups` | map of integer | yes |  |  |
| `missing_total` | integer | yes |  |  |
| `search` | object | yes |  |  |

### SavedSearches

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `searches` | array of object | yes |  | Each search: id, name, description, query, groups, created / updated at and by. |

### ScreenerGuide

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `about` | string | yes |  | How the rules work: patterns, macros, templates. |
| `change_paths` | string | yes |  | The path syntax changes use. |
| `groups` | array of string | yes |  |  |
| `params` | array of string | yes |  |  |
| `post_kinds` | array of string | yes |  |  |
| `schema` | object | yes |  | The rules document's JSON schema. |
| `vocab_names` | array of string | yes |  |  |

### ScreenerSetup

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `changed` | array of string | yes |  | Paths where the setup differs from the defaults, in the change-path syntax. |
| `defaults` | object | yes |  | config/review.yaml as shipped. |
| `edited` | boolean | yes |  |  |
| `groups` | array of string | yes |  |  |
| `in_use` | string | yes |  | The id of the setup in use. |
| `in_use_signature` | string | yes |  |  |
| `params` | array of string | yes |  |  |
| `post_kinds` | array of string | yes |  |  |
| `problem` | string | yes |  |  |
| `progress` | object | yes |  | Of the setup in use: candidates (papers on a list or with a picked figure), and of their review tasks: done, current (screened under the rules in use), waiting, failed, included, borderline. |
| `rules` | object | yes |  | The setup's rules (config/review.yaml's shape). |
| `setup` | object | yes |  | The setup's id, name, description and state, as in list_screener_setups. |
| `signature` | string | yes |  | The setup's signature: send it back as base_signature when saving. |
| `updated_at` | number or null | yes |  |  |
| `updated_by` | string | yes |  |  |
| `vocab_names` | array of string | yes |  |  |

### ScreenerSetups

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `in_use` | string | yes |  | The id of the setup in use. |
| `setups` | array of object | yes |  | Each setup, the default first: id, name, description, active (in use), builtin (the default), edited, signature, changed_count (places differing from config/review.yaml), based_on, updated_at, updated_by, problem (why it does not load). |

### Session

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `created_at` | string (date-time) | yes |  |  |
| `current` | boolean | yes |  |  |
| `expires_at` | string (date-time) | yes |  |  |
| `id` | string | yes |  |  |
| `ip` | string | no |  |  |
| `ip_name` | string | no |  | What the owner calls this address on the Logs screen. The owner's own list only. |
| `label` | string | no |  | The name you gave this device. |
| `last_seen_at` | string (date-time) | no |  |  |
| `user_agent` | string | no |  |  |

### SettingsResult

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `applied` | array of string or null | yes |  |  |
| `changes` | array of object or null | yes |  |  |
| `restart` | array of string or null | yes |  |  |
| `scripts` | array of string or null | yes |  |  |
| `unchanged` | array of string or null | yes |  |  |
| `version` | string | yes |  |  |

### SettingsSnapshot

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `error` | object or null | yes |  |  |
| `error.at` | string (date-time) | yes |  |  |
| `error.message` | string | yes |  |  |
| `error.origin` | string | yes |  |  |
| `file` | string | yes |  |  |
| `in_container` | boolean | yes |  |  |
| `secret_file` | string | yes |  |  |
| `sections` | array of object | yes |  |  |
| `sections[].help` | string | yes |  |  |
| `sections[].keys` | array of object | yes |  |  |
| `sections[].keys[].apply` | string | yes |  |  |
| `sections[].keys[].choices` | array of string | no |  | The only values the key takes, shown as a dropdown; empty when it takes any. |
| `sections[].keys[].default` | any | yes |  |  |
| `sections[].keys[].file_only` | boolean | yes |  | A path or the remote library's address or key: change it in config.yaml, never here. |
| `sections[].keys[].help` | string | yes |  |  |
| `sections[].keys[].in_file` | boolean | yes |  |  |
| `sections[].keys[].key` | string | yes |  |  |
| `sections[].keys[].locked` | boolean | yes |  |  |
| `sections[].keys[].name` | string | yes |  |  |
| `sections[].keys[].pending_restart` | boolean | yes |  |  |
| `sections[].keys[].running` | any | yes |  |  |
| `sections[].keys[].type` | string | yes |  |  |
| `sections[].keys[].value` | any | yes |  |  |
| `sections[].name` | string | yes |  |  |
| `stale` | boolean | yes |  |  |
| `version` | string | yes |  | Send it back when saving: a changed file is refused with a 409. |
| `writable` | boolean | yes |  |  |

### SheetMirror

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `sheet` | object | yes |  | available (google_sheets is on and has credentials), mode (off, one-way, two-way), spreadsheet_id, url, last_push, last_pull, error, refused (the last read-back was refused), note, pending, poll_seconds, default_mode. |

### SignIn

One of these:

1. An object:

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `ok` | boolean | yes |  |  |

2. An object:

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `challenge` | string | yes |  |  |
| `two_factor` | boolean | yes |  |  |

### SummariesQueued

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `kept` | integer | yes |  | Already summarised, left alone (send force to redo). |
| `queued` | integer | yes |  |  |
| `unknown` | integer | yes |  | Keys that are not library papers. |

### SummariesRollup

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `columns` | array of string | yes |  | The "**Subsection.**" headers the summaries carry, in first-seen order. |
| `extra` | array of string | yes |  | The extra columns from config/rollup-extra-columns.yaml. |
| `hashtags` | array of array of any | yes |  | [hashtag, papers] most used first. |
| `rows` | array of object | yes |  | One per paper: key, title, doi, year, journal, hashtags, parts {header: text} (the whole summary, in its parts), extra {name: snippets}, model, at. |
| `section` | string | yes |  |  |

### SummariesStatus

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `counts` | map of integer | yes |  | Summaries kept, by section. |
| `done` | integer | yes |  | Summaries made since the server started. |
| `failed` | integer | yes |  |  |
| `model` | string | yes |  |  |
| `provider` | string | yes |  | The provider config.yaml picks: claude, openai or gemini; "" when no key is set. |
| `queued` | integer | yes |  |  |
| `running` | array of string or null | yes |  | [paper key, section] being summarised now. |
| `sections` | array of array of string | yes |  | [key, display name] of each section. |

### SummaryDeleted

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `summary` | object or null | yes |  | The summary as it was, for undo (POST /api/summaries/put). |

### Theme

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `accent` | string | yes |  | The main color: what you can press. |
| `background` | string | no |  | The page. Left out: the mode's own. |
| `button` | object or null | no |  | How the theme's buttons look. A choice left out is the default (rounded, normal, raised, normal). |
| `button.case` | string | no | one of `normal`, `upper` |  |
| `button.depth` | string | no | one of `flat`, `raised`, `glossy` |  |
| `button.shape` | string | no | one of `square`, `soft`, `rounded`, `pill` |  |
| `button.weight` | string | no | one of `normal`, `medium`, `bold` |  |
| `dark` | object or null | no |  | A light theme's colors for dark mode, kept while it is light. Switching the theme to dark swaps them in. A light theme's light (or a dark theme's dark) is dropped. |
| `dark.accent` | string | yes |  | The main color: what you can press. |
| `dark.background` | string | no |  | The page. Left out: the mode's own. |
| `dark.overrides` | map of string | no |  | Worked-out colors replaced by name: text, accent, accentFg, accentText, second, secondFg, secondText, link, navLink, background, surface, nested, chrome, bar (the bar across the top), barText, info, infoBorder, border, rowOdd and rowEven (alternating table rows), and for each button variant V (Secondary, Success, Danger, Warning, Info, Light, Dark) btnV, btnVFg and btnVText. Leaving one out puts the readable color back. |
| `dark.second` | string | yes |  | Says where you are: active nav item, headings, info. |
| `dark.surface` | string | no |  | Cards. Left out: the mode's own. |
| `id` | string | yes |  | Lower-case letters, digits, - and _, up to 32. |
| `light` | object or null | no |  | A dark theme's colors for light mode, kept while it is dark. Switching the theme to light swaps them in. |
| `light.accent` | string | yes |  | The main color: what you can press. |
| `light.background` | string | no |  | The page. Left out: the mode's own. |
| `light.overrides` | map of string | no |  | Worked-out colors replaced by name: text, accent, accentFg, accentText, second, secondFg, secondText, link, navLink, background, surface, nested, chrome, bar (the bar across the top), barText, info, infoBorder, border, rowOdd and rowEven (alternating table rows), and for each button variant V (Secondary, Success, Danger, Warning, Info, Light, Dark) btnV, btnVFg and btnVText. Leaving one out puts the readable color back. |
| `light.second` | string | yes |  | Says where you are: active nav item, headings, info. |
| `light.surface` | string | no |  | Cards. Left out: the mode's own. |
| `mode` | string | yes | one of `light`, `dark` |  |
| `name` | string | yes |  | 1 to 60 characters. |
| `overrides` | map of string | no |  | Worked-out colors replaced by name: text, accent, accentFg, accentText, second, secondFg, secondText, link, navLink, background, surface, nested, chrome, bar (the bar across the top), barText, info, infoBorder, border, rowOdd and rowEven (alternating table rows), and for each button variant V (Secondary, Success, Danger, Warning, Info, Light, Dark) btnV, btnVFg and btnVText. Leaving one out puts the readable color back. |
| `second` | string | yes |  | Says where you are: active nav item, headings, info. |
| `surface` | string | no |  | Cards. Left out: the mode's own. |

### TransferPart

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `clashes` | array of string | yes |  | The bundle's names the account already had, at most 50; the counts cover the rest. |
| `imported` | integer | yes |  | Records imported as new ones. |
| `merged` | integer | yes |  | Records whose items went into the account's record of the same name (on_name_clash merge). |
| `name` | string | yes |  | The part: a kind of record, as the app registered it. |
| `skipped` | integer | yes |  | Records not imported: a name clash under skip, what the account already had of its own, or a file whose bytes the bundle does not hold. |

### User

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `created_at` | string (date-time) | yes |  |  |
| `disabled` | boolean | yes |  | Switched off, or its expiry has passed. |
| `display_name` | string | yes |  |  |
| `expired` | boolean | yes |  | Whether expires_at has passed. |
| `expires_at` | string (date-time) or null | yes |  | When the account stops working, or null for never. |
| `id` | integer | yes |  |  |
| `kind` | string | yes | one of `person`, `service`, `owner` | person; service for an account with API keys only (ProjectPortal's own); owner for the owner's own account in an instance. |
| `login_link` | [`LoginLink`](#loginlink) or null | yes |  | The account's live login link, or null. |
| `owner` | boolean | yes |  |  |
| `role` | string | yes | one of `instance_admin`, `admin`, `user`, `viewer` |  |
| `two_factor` | boolean | yes |  |  |

### UserDataNotCopied

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `name` | string | yes |  |  |
| `reason` | string | yes |  |  |

### UserDataPart

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `clashes` | array of string | yes |  | The source's names the target already had, at most 50; the counts cover the rest. |
| `copied` | integer | yes |  | Records copied as new ones. |
| `merged` | integer | yes |  | Records whose items went into the target's record of the same name (on_name_clash merge). |
| `name` | string | yes |  | The part: a kind of record, as the app registered it. |
| `skipped` | integer | yes |  | Records not copied: a name clash under skip, or what the target already had of its own. |

### ViewLink

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `auto_open` | boolean | yes |  | Whether the view opens without the visitor pressing Open view. |
| `created_at` | string (date-time) | yes |  |  |
| `created_by` | integer | yes |  | Who made it: the account itself, or an admin. |
| `expires_at` | string (date-time) or null | yes |  | null when it never expires. |
| `id` | string | yes |  |  |
| `label` | string | yes |  |  |
| `last_used_at` | string (date-time) or null | yes |  |  |
| `live` | boolean | yes |  | Whether it still opens the account: not revoked, expired or used up. |
| `max_uses` | integer | yes |  | Visits it allows. 0 when unlimited. |
| `revoked_at` | string (date-time) or null | yes |  |  |
| `show_banner` | boolean | yes |  | Whether the visitor sees a banner saying this is a read-only view. |
| `user_id` | integer | yes |  |  |
| `uses` | integer | yes |  | Visits so far. |

### WebDAVLibraries

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `libraries` | array of [`WebDAVLibraryChoice`](#webdavlibrarychoice) | yes |  |  |

### WebDAVLibraryChoice

| Field | Type | Required | Limits | Description |
|---|---|---|---|---|
| `label` | string | yes |  | The owner's note on what it is for. May be empty. |
| `name` | string | yes |  | Its WebDAV name: what library is set to. |
| `primary` | boolean | yes |  | true for the one read when no library is named. |
