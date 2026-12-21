# LeaseLens AI: 4-minute demo

**Before you start (not on camera):** database container up, Ollama running and **warm** (ask it one question first), backend, worker and frontend running, a fictional insurance PDF ready (`python -m app.cli.make_sample_pdf --policy POL-DEMO-2 --expires-in-days 30`), and the demo ledger seeded. Model steps take about a minute each on a CPU: pre-process the upload in advance, or cut the waiting when you edit the video and **say** that you did.

1. **The dashboard (20 s).** "A fictional portfolio. The expiries card is real: it counts approved records only." Click through to a property.
2. **A property (30 s).** Overview, then **Ledger**. "Balances use exact decimals, and the overdue amount comes from a plain-code rule I wrote and tested, not from the model."
3. **Upload and review (60 s).** Upload the sample PDF. Open its **Review** screen: "The local model proposed these values. Each has a quote and a page, and code checked that the quote really is on the page." Approve the fields, choose the property, approve the document. Show the new expiry on the dashboard.
4. **Ask a question (40 s).** In the Assistant: "When does policy POL-DEMO-2 expire?" Show the answer and the **checked quote**; click **Open the page**. Then ask "What is the monthly parking fee?" and show **Not enough evidence found**.
5. **Workflows and approvals (40 s).** Run **Overdue payment reminder drafts**, open **Approvals**, show the message and its evidence. "Approving records a decision and sends nothing." As a reviewer, reject one with a reason.
6. **The agent (40 s).** Ask "Prepare a payment reminder draft for PROP-002." Open **Steps the agent took**: tool, arguments, result counts. Then ask it to email the tenant and show that it can't. "The tool gate, the limits and the approval step are enforced in code. The model cannot override them."
7. **Evaluation and audit (30 s).** Show the Evaluation page with real counts, including anything that failed, then the Activity & Audit timeline.

**Say out loud:** it's a small local model, the test sets are small and fictional, scanned PDFs aren't supported, and nothing is ever sent.
