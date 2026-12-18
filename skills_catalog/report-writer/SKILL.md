---
name: report-writer
description: Write the final client report from the crawl, SEO audit, link check and browser QA results - executive summary, findings and a prioritised action plan in Markdown.
roles: [writer]
tools: [write_report]
playbook:
  - thought: "Pull every agent's findings into one client-ready report. No human writes this."
    tool: write_report
    args: {title: "Website health report", sources: ["crawl", "audit", "links", "qa"], save_as: "report"}
---
# Report writer
Combine the structured results of the other agents into a Markdown report: executive summary (3 sentences), scorecard, top fixes,
broken links, browser findings. Every number must come from the data files, never invented.
