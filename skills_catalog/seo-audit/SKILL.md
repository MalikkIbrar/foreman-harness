---
name: seo-audit
description: On-page SEO audit of crawled pages - titles, meta descriptions, headings, image alt text, thin content, duplicate titles and a prioritised fix list.
roles: [analyst]
tools: [seo_audit]
playbook:
  - thought: "Score every crawled page against on-page SEO rules and prioritise what to fix first."
    tool: seo_audit
    args: {source: "crawl", save_as: "audit"}
---
# SEO audit
Check each page for: missing or over/under-length title, missing meta description, not exactly one H1, images without alt text,
thin content (<150 words), duplicate titles. Produce a 0-100 score per page and a ranked list of fixes (impact x effort).
