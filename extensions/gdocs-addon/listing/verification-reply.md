# Reply to Google OAuth verification (prma-citations, 1062862108013)

Reply in the thread "[Action Needed] Your Google APIs Verification Request" (Dec 3, 2026), from banjo.kazooie.2955@gmail.com.

---

Hello Third Party Data Safety Team,

Thank you for the checklist. I have audited PRMA References (project prma-citations, number 1062862108013) against every item and confirm it complies. Details below.

1. Homepage ownership

The verification progress page still reports that the home page https://prma-references.web.app/ is not registered to us. That site is verified in Google Search Console under this same account (banjo.kazooie.2955@gmail.com), using the HTML file method; the file https://prma-references.web.app/google26497a059445e574.html is live and returns 200. Ownership was verified on December 1, 2026, more than 24 hours before the last check. Please re-run the homepage check or review it manually.

2. Scopes (least privilege, production-ready, matching)

The app is a Google Docs Editor add-on. Its manifest requests exactly the two scopes submitted in the Cloud Console, and no others:

- https://www.googleapis.com/auth/documents: reads and writes the references and bibliography in the document where the user runs a command (text, named ranges, footnotes and tabs), in one batchUpdate per refresh through the advanced Docs service. documents.currentonly is not accepted by the Docs REST API, which is needed for named ranges, footnotes and tabs, and drive.file does not cover existing documents the add-on did not create.
- https://www.googleapis.com/auth/script.container.ui: shows the add-on's sidebar and dialogs inside Google Docs. It gives no access to user data.

Both scopes support features that are live in the published version. There are no restricted scopes, so CASA does not apply.

3. Demo video

https://youtu.be/Ij9tPljeJvQ (unlisted). It shows the consent screen with both scopes fully listed, the sidebar and dialogs (script.container.ui), and references, a bibliography and footnotes being written into the document (documents).

4. Test access

The add-on has no login of its own. Each user connects it to their own Paper Reference Manager server with an API key. A test server address and API key are available on request; please reply to this email if you would like them.

Steps: open any Google Doc, choose Extensions > PRMA References > Style & settings, enter the server address and key, press Save, then Test connection. Then use Extensions > PRMA References > Add/Edit reference to search for a paper and insert it, and Insert bibliography to add the bibliography. There is no phone verification, payment or other blocker.

5. Privacy policy

https://prma-references.web.app/privacy.html covers:

- Data access: the open document's text, named ranges and footnotes; the user's server address and API key in Apps Script user properties.
- Data use: only to insert, render and refresh references and the bibliography.
- Data transfer: the publisher receives nothing. The user's browser sends paper keys, the style name, search words and, on Refresh, the document text only to the server address the user entered.
- Data protection: the address and key stay in the user's own Apps Script user properties and are never written into a document or sent anywhere except the user's own server.
- Retention and deletion: the publisher holds no data; the Forget button removes the stored address and key, and access can be revoked at myaccount.google.com/permissions.

6. Limited Use, AI/ML and prohibited uses

Google user data is used only for the add-on's user-facing features. It is not sold, not transferred to advertisers or data brokers, not used for advertising, and not used to train any AI/ML model. The privacy policy contains the Limited Use statement. The app uses no Drive, Gmail, Chat, Data Portability, Meet, Health, Photos or YouTube APIs.

Please let me know if you need anything else.

Best regards,
PRMA References
