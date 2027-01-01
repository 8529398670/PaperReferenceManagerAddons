# Microsoft Marketplace listing: PRMA References

Fields for Partner Center (offer `prma-references`, Office add-in). The store manifest is `extensions/gdocs-addon/site/word/manifest.xml`, built by `scripts/build_office_site.sh`.

## Name

```
PRMA References
```

## Summary (one sentence, plain text)

```
Cite papers from your own Paper Reference Manager library in Word, PowerPoint and Excel, and build the bibliography in any CSL style.
```

## Description (simple HTML allowed)

```
<p>PRMA References lets you cite papers from your own Paper Reference Manager (PRMA) library while you write in Word, make slides in PowerPoint or keep tables in Excel, and builds the bibliography from those references.</p>
<p><b>Features</b></p>
<ul>
<li><b>Add/Edit Reference.</b> Search your library by title, author or DOI, pick one or more papers, and insert the reference at the cursor. Put the cursor in an existing reference to change which papers it cites.</li>
<li><b>Bibliography.</b> Insert the bibliography at the cursor in Word, as a References slide in PowerPoint, or as a References sheet in Excel, and keep it up to date.</li>
<li><b>Refresh.</b> Render every reference and the bibliography again, for example after moving or deleting references so that numbered styles renumber. Citations pasted in as plain text, such as "(Smith et al., 2020)" or "[3]", are found and turned into managed references.</li>
<li><b>Reference styles.</b> Choose any CSL style your PRMA offers, such as APA, Chicago or IEEE, and change it at any time. In Word, note styles place each reference in a footnote.</li>
</ul>
<p><b>Requirements</b></p>
<p>PRMA References is an enterprise add-in: it works with a Paper Reference Manager server that your organization, your lab or you run, and needs an account there. Ask your PRMA administrator for an account, or see <a href="https://prma-references.web.app/office.html#account">how to get one</a>. You then need the server's https address and an API key, made in PRMA under Account, API keys. Open Style &amp; Settings in the PRMA group on the Home tab, enter the address and key, and press Save.</p>
<p><b>Your data stays with you</b></p>
<p>The add-in has no server of its own. It talks only to the PRMA server you connect it to. The address and key are kept on your computer, in the add-in's own storage, never in a document, and nothing is sent to the publisher or to any third party.</p>
```

## Search keywords (up to 3)

```
citations
bibliography
CSL
```

## Images

- Icon: `icon-300.png` (300 x 300), in this folder.
- Screenshots: 1366 x 768 PNG, at least one, up to five. The set submitted on 2027-01-01, in order:
  `screenshot-1-word-picker.png`, `screenshot-2-word-document.png`, `screenshot-3-excel-table.png`,
  `screenshot-4-excel-references.png`, `screenshot-5-powerpoint.png`. Microsoft requires that no other
  add-in shows in the ribbon and that Word, Excel and PowerPoint are all shown (policy 100.3.2.1).
