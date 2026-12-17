# Manual accessibility review plan

| Area | Manual exercise | Expected behavior |
| --- | --- | --- |
| Keyboard | From the landing page, use the skip link and Tab through sign-up, import, risk review and export. Repeat with Shift+Tab and Enter. | Visible focus follows a logical order. Each primary action works without a pointer. |
| Screen readers | Use NVDA with Firefox or Edge, and VoiceOver with Safari if available. Review the workspace, findings, grouped controls, status messages and model warnings. | Headings, form labels, errors and current states are announced clearly. |
| Focus and disclosures | Open confirmation panels, choose Cancel and confirm using a fictional repository. Open and close rollback and diagnostics disclosures. | Focus remains visible, lands on the next appropriate control and avoids hidden controls. |
| Charts and tables | Change date, repository and severity using the keyboard. Navigate comparative metrics and inspect the graph's table and relationship alternative. | Values, relationship direction and status remain understandable with audio, text and without color. |
| SQL editor | Edit SQL, review rollback, save a version, open the diff and revalidate using only keys. Check editor navigation with a screen reader. | Focus can enter and leave CodeMirror. Labels and review state are clear. Unsaved edits do not inherit prior validation. |
| Contrast and zoom | Review both themes at 200% zoom and at 320, 375, 768, 1024, 1440 and 1920 CSS pixels. Enable reduced motion. | Important controls remain present, content fits or uses labeled local scroll regions, and status does not rely on color alone. |
| Downloads | Generate one report per format and check the document's contents with assistive technology. | The action and completion are announced. JSON and CSV provide structured alternatives to the untagged PDF summary. |

Record the OS, browser, screen reader, date, result and reproduction notes per case. Automated axe results do not certify compatibility with assistive technology. The complete manual screen-reader exercise remains pending.
