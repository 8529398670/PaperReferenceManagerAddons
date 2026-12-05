"""The Import screen's papers: PDFs dropped on the page and URLs pasted into
it, each turned into a library item with its PDF where one can be had.

  proxy.py    the library proxy (EZproxy): a URL to its proxied form and back
  fetch.py    the one outbound fetcher, held to public hosts on every hop
  resolve.py  one URL or one PDF -> metadata, a PDF, a stored item
  pdfmeta.py  what a PDF says about itself (DOI, arXiv id, title)
  jobs.py     each person's import, run in the background and polled

Papers are stored exactly as the Zotero plugin's are (app/library/ingest.py),
so the library's watcher picks them up and search finds them seconds later.
"""
