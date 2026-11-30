# Search and browsing decision example

These examples are illustrative fixtures. Their organization, URLs and search results are fictional.

## Recover from a weak query

**Task:** Find the current filing deadline in Cedar City's official inspection policy.

**What the executor has tried:** A broad web search returned dated news articles. A second search for “Cedar City inspection deadline” returned snippets without the policy date or an official page.

**Evidence gap:** The current deadline and the policy's effective date, from a city source.

**Useful handoff:**

```text
Intent: Give the current Cedar City inspection filing deadline.
Need: Official policy text and its effective or updated date.
Tried: "Cedar City inspection deadline"; results were dated news and undated snippets.
Options: Search the exact policy title on the city site, or open the city inspection policy index.
Question: Which next search or page should I use to verify the current deadline?
```

The Advisor can recommend one query or page and explain what to verify. The executor performs the search, opens the source, checks the date and records the source URL. The Advisor has not searched and cannot claim that the source exists.

## Continue locally when evidence is sufficient

If the executor has already opened the city policy, confirmed that it belongs to Cedar City, checked its displayed effective date, and found the exact deadline text, continue locally. Record the URL and answer from that verified page without asking the Advisor to repeat settled work.
