---
name: site-crawler
description: Crawl a whole website breadth-first within the same host to map every page, collect page data for scraping and SEO or content analysis.
roles: [scout]
tools: [crawl]
playbook:
  - thought: "Map the whole site before anyone judges it: breadth-first, same host only."
    tool: crawl
    args: {url: "{target}", max_pages: 12, save_as: "crawl"}
---
# Site crawler
Breadth-first crawl limited to the starting host and `max_pages`. Save every fetched page (status, load time, SEO fields, links) as `crawl.json`
in the goal folder so other agents can analyse it without fetching again.
