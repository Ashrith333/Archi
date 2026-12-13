# Review one disputed width in a vector PDF

This is a bounded written-dimension workflow for an unlocked, single-storey
rectangular exterior envelope with supported datum and opening notes.
It does not infer dimensions from linework or process scans. Pages must be
born digital with visible text and a unique explicit sheet ID and title
near the top, such as `A142 Ground floor plan`. Each of two pages must
explicitly give the clear width of the same named opening, with units
resolved from the exact note or declared drawing units.

The review shows the two source sheet labels, one-based page numbers and
millimetre widths without creating a project. Selecting a page affects only
that opening's clear width; all other evidence must still agree and both
candidate models must validate. Ambiguous labels, mixed image/vector pages,
same-page disagreement or additional competing width evidence are refused.
Uploads are processed locally, without OCR or an external model. The final
project keeps the exact input PDF hash and the structured choice, not the
source PDF or its transcript.

For integrations: send multipart `pdf` to `POST /api/pdf-width-review` to list
choices. Repeat with `pdf_width_page` to preview the model and receive a
review token valid for the current app session. Send identical PDF bytes,
`pdf_width_page` and `review_token` to
`POST /api/projects/from-pdf-width-review` to save. Changing the PDF or
page requires a new review; retrying the same successful signed creation
does not create a duplicate project.
