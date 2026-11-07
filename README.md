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

Open the local URL printed by Gradio. Click Snap still, change the category and colors, then Confirm, Retry or Discard. Confirm saves the edited metadata and transparent PNG and adds it to the current session's gallery. Retry and Discard do not save. Unsupported uploads can be recovered with Load sample. The source still can be downloaded from the image toolbar for testing the matching upload.

## Camera preview and Snap

The pilot browser is **Vivaldi** on Windows 11 with a Logitech C920e. Open the app
at its printed localhost URL, click **Start camera**, and allow camera access.
Choose the C920e in the browser camera settings if another camera is selected.
The active status shows the selected device. **Stop camera** releases the camera
and clears the preview; closing the page also releases it. Audio is never requested.
If access is denied, allow Camera in Vivaldi's site settings and check Windows
camera privacy settings, then click Start camera again (reload if required).
If the camera is busy, close other camera apps and retry.

Present one garment and click **Snap camera**. Only the frozen frame goes to
inference. Each accepted Snap starts a new item. Retry processes the same
pixels. Discard releases them and lets you snap again. The prototype uses
the first detection and blocks Confirm when segmentation fails. The demo
backend recognizes only the exact sample PNG. Use **Snap still** with the
sample to exercise a successful review until the camera backend lands in A4-11.

Run camera lifecycle tests with Node.js 18 or newer: `node --test tests/test_camera.cjs`.
For the physical pilot check in Vivaldi:

1. Deny camera permission; verify the recovery message and absence of a preview.
2. Allow permission and retry; verify a moving C920e preview and active indication.
3. Present a garment without clicking Snap. Verify no review opens and no listing
   or image is added under the data directory.
4. Stop; verify the video clears, the camera indicator turns off (when no other
   app uses it), and another camera app can acquire the C920e. Restart the preview.
5. Unplug the camera and verify recovery guidance. Reconnect and retry. Close the
   tab while active and verify camera release.

Automated tests use simulated media tracks; the physical Vivaldi/C920e checklist
must be run on the pilot workstation before pilot acceptance.

Confirmed listings are stored in `data/listings.sqlite3` and `data/images/`. Set `SLS_DATA_DIR` to change this location. Back up the entire directory together while the app is stopped. Only processed cutouts are persisted.

Each browser session receives a new session identifier, displayed above its saved items. To reopen a session after an app restart, set its displayed identifier before launching:

```powershell
$env:SLS_SESSION_ID = 'paste-the-session-identifier-here'
.\.venv\Scripts\python.exe app.py
```

Unset `SLS_SESSION_ID` to return to separate browser sessions. New sessions hide earlier items without deleting them. Repeated confirmation of the same capture creates one listing. A failed save keeps the review available for retry and removes its partial image; startup also removes images left by interrupted, uncommitted saves. The managed images directory is exclusively for application assets.
