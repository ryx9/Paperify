# Printable output checking plan

Run from `Paperify/`:

```sh
QT_QPA_PLATFORM=offscreen uv run python -m unittest discover -s tests -v
QT_QPA_PLATFORM=offscreen uv run python tools/render_output_audit.py /tmp/paperify-audit
pdftoppm -png -r 120 /tmp/paperify-audit/feature-matrix.pdf /tmp/paperify-audit/feature
```

Inspect every rendered page at 100% and print representative pages on A4 at actual size. Check the PDF against the saved test and preview. Repeat after changes to the renderer, fonts, paper dimensions or question model. The generated examples are synthetic and do not touch the test library.

| Area | Cases and acceptance checks | Current coverage |
| --- | --- | --- |
| Header | Empty, partial, long and mixed-language details; check labels, alignment, wrapping and printable margins. | The feature matrix covers code, session, title, date, syllabus and all core detail fields. |
| Urdu and mixed text | Urdu-only and mixed-script title, section, prompt, options, columns and metadata; check shaping, punctuation, numbering and Jameel Noori Nastaleeq output. | Font registration and mixed sample text are automated; a fluent Urdu reader should review additional punctuation and line-wrap cases. |
| Question formats | All listed formats, MCQ, matching, clocks, image prompts, equations and multi-column activities; no lost, duplicated or overlapping content. | The feature matrix creates every type and validates its prompt is present in generated documents; representative pages are visually reviewed. |
| Answers | None, ruled lines, four-line English, blank space and box at sizes 1 and 20; questions-only removes only answer areas. Check guides, usable writing space and page transitions. | Answer styles and questions-only behaviour are automated; the matrix visually covers the improved four-line guides. |
| Images | Portrait, landscape, tiny and large images at left, centre and right; preserve aspect ratio, avoid clipping and match saved placement after reopening. Check bad and missing image data. | Geometry and persistence automated; portrait and landscape rendered; invalid data and all placements require visual review. |
| Pages | Empty paper, full page, boundary crossing, oversized question, many sections and long paper. No clipped lines, orphaned instruction, extra blank pages or missing material. | Conservative question-break regression automated; mixed and long examples generated. Long questions may span pages; orphan control and all boundary cases require further work. |
| Preview and export | Compare preview to PDF with and without answer space, including image placement. PDF pagination and preview may differ. | Preview content and placement persistence automated; page-by-page comparison remains manual. |
| Physical printing | A4 at 100%, grayscale, common printer margins, legible Urdu, guide spacing and image contrast. | Not yet physically printed. |
| Durability | Save, close, reopen, reorder sections/questions and export again; import legacy CSV; missing font and invalid image should report a useful error. | Save, image placement and legacy CSV automated; full reorder/reopen and failure paths need further checks. |

A passing automated suite is not a substitute for the visual and physical checks above. Record the application version, OS, printer settings, inputs and resulting PDFs for each release.
