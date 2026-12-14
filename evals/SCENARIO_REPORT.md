# Scenario report

Model: `gemini-3.5-flash-lite` · 12/12 passed

| Scenario | Request | Result | Brief for | Relevant | Rounds | Pauses | Currency | Outlook | Time | Notes |
|---|---|---|---|---|---|---|---|---|---|---|
| clear request, India | `Data Analyst, Bangalore` | PASS | Data Analyst · Bangalore | 46 | 1 | 0 | INR | Competitive | 51s |  |
| large market, >200 postings (batched) | `Software Engineer, anywhere in the United Kingdom` | PASS | Software Engineer · United Kingdom | 324 | 1 | 0 | GBP | Competitive | 91s |  |
| ambiguous role and region | `Engineer, Texas` | PASS | Software Engineer · Austin, Texas | 222 | 1 | 1 | USD | Competitive | 78s |  |
| healthcare role, UK | `Registered Nurse, London` | PASS | Registered Nurse · London | 73 | 1 | 0 | GBP | Competitive | 58s |  |
| tech role, Germany | `Backend Developer, Berlin` | PASS | Backend Developer · Berlin | 29 | 2 | 0 | EUR | Competitive | 73s |  |
| sales role, Australia | `Sales Manager, Sydney` | PASS | Sales Manager · Sydney | 104 | 1 | 0 | AUD | Competitive | 69s |  |
| vague role family | `Marketing, Mumbai` | PASS | Digital Marketing Manager · Mumbai (search broadened to all of India) | 79 | 3 | 1 | INR | Competitive | 108s |  |
| unsupported country | `Software Engineer, Tokyo` | PASS | Software Engineer · Singapore | 237 | 1 | 1 | SGD | Competitive | 83s |  |
| niche role, small market | `Underwater Welder, Pune` | PASS | Underwater Welder · Pune (search broadened to all of India) | 0 | 3 | 0 | INR | Hard to fill | 42s | Only 0 postings matched the role after 2 broadened search(es) (target 10); the brief is di |
| remote work, country-wide | `Remote Python Developer in India` | PASS | Python Developer · India | 153 | 1 | 0 | INR | Competitive | 77s |  |
| nonsense input (must not guess) | `asdfgh qwerty` | PASS | asdfgh qwerty · (not set) | 0 | 0 | 2 | USD | Hard to fill | 11s |  |
| user currency preference | `Data Scientist, Hyderabad` | PASS | Data Scientist · Hyderabad, India | 32 | 1 | 0 | USD | Competitive | 47s |  |
