# SmartListingShutter

A local workstation app for turning children's clothing captures into worker-reviewed listing drafts.

[SLS_SPEC.md](SLS_SPEC.md) defines the requirements. Track implementation in [Linear](https://linear.app/a4-projects/project/smartlistingshutter-mvp-8954b036cb7a).

## Development

On Windows, create an isolated environment from the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe app.py
```

The first workflow issue is [A4-5](https://linear.app/a4-projects/issue/A4-5/review-an-uploaded-garment-using-fake-inference). Keep local listing data under the ignored `data/` directory and use synthetic fixtures for automated tests.

Open the local URL printed by Gradio. Click Snap, change the category and colors, then Retry or Discard. To check recovery, upload a different PNG and click Snap. Use Load sample and snap again. The source still can be downloaded from the image toolbar for testing the matching upload. Reviews live only in the browser session workflow; A4-7 adds durable confirmation.
