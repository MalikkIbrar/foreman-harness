---
name: link-checker
description: Check every internal and external link found on a site for broken links, 404 and 500 errors, slow responses and redirects.
roles: [analyst]
tools: [check_links]
playbook:
  - thought: "Broken links hurt rankings and trust - test every link the crawler found."
    tool: check_links
    args: {source: "crawl", save_as: "links"}
---
# Link checker
Request each unique link (HEAD, falling back to GET). Report status codes, redirects and anything slower than 1 second.
