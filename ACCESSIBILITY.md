# Accessibility

LeaseLens AI is a portfolio project. This page says what has been checked, what has not, and how to check it.

## Checked automatically
Automated rules (axe-core) run in the test suite on the agent step list, the draft approval card and the
ledger entry form, in their main states: labels, names, list and definition-list structure, ARIA references.
These rules cannot check colour contrast, keyboard flow, focus visibility or screen-reader behaviour.

## Built in by design
- Every form control has a visible label, and every error message is tied to its field and announced.
- Status is always shown as words (for example "Approved", "Refused"), never by colour alone.
- Spinners stop animating when the system's reduced-motion setting is on.
- Page structure uses real tables with captions and column headers, lists and headings.
- Long-running work shows a real elapsed timer, not a fake progress bar.

## To check by hand (record the result in the table)
1. **Keyboard only.** Using only Tab, Shift+Tab, Enter, Space and the arrow keys, complete each flow below.
   Focus must always be visible, and never trapped.
2. **200% and 400% zoom.** Nothing is cut off, and only tables scroll sideways.
3. **A 360 px wide window.** Everything is reachable.
4. **Reduced motion.** Windows Settings > Accessibility > Visual effects > Animation effects: off.
5. **Lighthouse and axe DevTools** (free, in Chrome or Edge DevTools) on each page. Colour contrast is only
   checked here.
6. **Screen reader smoke test** (Narrator: Win+Ctrl+Enter) on sign-in, one approval card and one assistant answer.

| Flow | Keyboard only | 200% zoom | 360 px | Lighthouse score | Contrast problems |
|---|---|---|---|---|---|
| Sign in | | | | | |
| Properties: add and edit | | | | | |
| Upload and review a document | | | | | |
| Assistant: ask a question | | | | | |
| Workflows: run one | | | | | |
| Approvals: approve and reject | | | | | |
| Agent: send a message | | | | | |
| Activity & audit: filters | | | | | |

## Known gaps
- Dark theme only; the light theme is not built and the system colour preference is ignored.
- The document review screen shows the extracted text of each page, not the original page image.
- No full audit by a person using a screen reader has been done.
