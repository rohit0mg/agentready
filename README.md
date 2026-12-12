# AgentReady

Zero-dependency AI Agent Readiness scanner and `llms.txt` generator for SaaS and business websites.

## What `scanner.py` checks
- `/llms.txt` and `/llms-full.txt` availability and validity
- `/robots.txt` rules for `GPTBot`, `ClaudeBot`, `PerplexityBot`, `OAI-SearchBot`, and `Google-Extended`
- `Schema.org` `application/ld+json` structured data types
- Title, meta description, and OpenGraph completeness
- Auto-generates a ready-to-deploy `llms.txt` draft when missing

## Quick Start
```bash
python3 scanner.py https://example.com
```

Live demo: https://rohit0mg.github.io/agentready/
