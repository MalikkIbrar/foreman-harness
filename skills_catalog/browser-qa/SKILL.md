---
name: browser-qa
description: Open pages in a real browser, take screenshots, scroll, click navigation, measure load time and capture console errors - visual QA and browser testing.
roles: [inspector]
tools: [browse]
playbook:
  - thought: "Look at the site the way a customer does: real browser, real rendering."
    tool: browse
    args: {url: "{target}", steps: ["screenshot", "scroll", "screenshot", "click_nav", "screenshot"], save_as: "qa"}
---
# Browser QA
Drive a real Chromium: load the page, capture a screenshot, scroll, follow the first navigation link and capture again.
Record load time, HTTP status and any console errors. Screenshots are streamed live to the dashboard.
