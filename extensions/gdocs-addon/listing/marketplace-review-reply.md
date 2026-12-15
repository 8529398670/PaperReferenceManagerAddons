Reply to the Google Workspace Marketplace Reviews Team's email of 2026-12-14 ("PRMA References (1062862108013) - Google Workspace Marketplace Review"). The API key is not recorded here: it is in the demo server's config/reviewer-key-google.txt.

---

Hello,

Thank you for starting the review of PRMA References (1062862108013). Here are the test details and the video.

Test access

The add-on connects to the user's own Paper Reference Manager server, so it needs a server address and an API key. It has no sign-in or allowlist of its own, so gsmtestuser@marketplacetest.net can use it as is. This demo server holds 12 sample papers:

PRMA address: (the demo PRMA address)
API key (valid until 13 June 2027): [PASTE KEY HERE]

Steps

1. In a Google Doc, open Extensions > PRMA References > Style & settings. The first time in a document, approve the permissions and select that document in the Google Picker.
2. Enter the PRMA address and the API key, press Save, then Test connection.
3. Place the cursor in the text and choose Extensions > PRMA References > Add/Edit reference. Search for a paper, select it and press Enter.
4. Choose Extensions > PRMA References > Insert bibliography.

Video

Live screen recording: https://youtu.be/P36VHue9Tpw

It shows the OAuth consent screen and each scope in use:
- drive.file: the Picker gives the add-on access to the current document only.
- documents.currentonly: finds the cursor and inserts the reference in the open document.
- script.container.ui: shows the add-on's dialogs and sidebar.

OAuth verification for this project was approved on 14 December 2026.

Kind regards,
PRMA References
