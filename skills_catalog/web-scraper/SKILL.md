---
name: web-scraper
description: Fetch web pages and extract structured data - titles, headings, links, images, text and contact details - for scraping and data collection tasks.
roles: [scout]
tools: [fetch_page]
playbook:
  - thought: "Fetch the landing page first to see how the site is structured."
    tool: fetch_page
    args: {url: "{target}"}
---
# Web scraper
Fetch the page, extract title, meta description, headings, links, images and visible text. Respect robots rules and the host allow-list.
Return structured JSON, never prose. Note anything that failed to load.
