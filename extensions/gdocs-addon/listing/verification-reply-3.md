Reply sent 2026-12-12 to Google's 2026-12-09 review email (thread "[Action Needed] OAuth Verification Request Acknowledgement", project prma-citations).

---

Hello,

Thank you for the review. We have addressed all three items for project 1062862108013 (prma-citations).

Confirming narrower scopes

The broad https://www.googleapis.com/auth/documents scope has been removed from the add-on's code (appsscript.json) and from the Cloud Console. The add-on now requests only:

- https://www.googleapis.com/auth/drive.file (non-sensitive): the first time the add-on is used in a document, it opens the Google Picker pre-navigated to that document with setFileIds. The user selects it, and the add-on then reads and writes only that file through the Docs API (advanced Docs service).
- https://www.googleapis.com/auth/documents.currentonly (non-sensitive): DocumentApp access to the open document only, used to find the cursor and insert the reference there.
- https://www.googleapis.com/auth/script.container.ui: shows the add-on's dialogs and sidebar inside Google Docs.

Demo video

A new uninterrupted, live screen recording: https://youtu.be/P36VHue9Tpw

It shows the OAuth consent screen with the three scopes, then each scope in use: the Picker granting drive.file access to the current document only, the add-on's dialog (script.container.ui), and the reference being inserted at the cursor with the bibliography updated in that document. The Data Access page in the Cloud Console has been updated with the same link.

Privacy policy

The privacy policy now has a "How data is protected" section describing our data protection mechanisms (TLS-only connections, credentials kept only in the user's own encrypted Apps Script user properties, no cookies, least-privilege scopes, no publisher-side data store, and user-controlled deletion and revocation), and lists the new scopes:
https://prma-references.5404097.org/privacy.html

Please continue the verification.

Kind regards,
PRMA References
