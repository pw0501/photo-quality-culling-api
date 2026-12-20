# Product Image QA & Best Photo Picker by SKU

Choose a main photo for each product variant, keep backup URLs, and flag images that need a second look. Send product rows, image URLs, uploaded files or a ZIP. Get an Apify Dataset, a JSON shortlist and an optional multilingual HTML report. Image analysis runs inside the Actor using Pillow and NumPy.

## Before you run · v1.6.1

**Back up the originals. Always inspect them before deleting, editing, publishing or making business decisions.** The Actor neither modifies nor deletes your source images. Keep, review, reject, duplicate, composition and editing suggestions are automated estimates. An important image can be rejected and a poor image can pass. Scores do not establish authenticity, ownership, consent, technical suitability or marketplace acceptance.

Submit only files and links you may lawfully access and process. Obtain any required permissions for identifiable people, customer images and copyrighted work. Do not submit credentials, confidential records or images you lack permission to process. For sensitive work, remove unnecessary metadata before upload and enable **Privacy mode**.

### Privacy notice and controls

The Actor processes your inputs on Apify to download, score, group and return the requested images and results. Source hosts receive download requests. Image analysis uses local libraries inside the Actor and does not send images to an external AI service. Apify hosts the run and storage. This Actor does not sell inputs or use them for model training. Access to results depends on the running account, resource permissions and any support sharing or signed links.

| Control | Default | Effect |
| --- | --- | --- |
| `privacyMode` | Off | When enabled, use numbered source and archive references, alias SKU/variant groups and omit EXIF fields, face checks, hashes and reusable links from published results. Overrides GPS and HTML options, skips previews and forces checkpoint cleanup. Review by `sourceIndex` and `archiveIndex` (1-based, supported entries in archive order). Group recommendations without reusable URLs require manual review. |
| `cleanupCheckpoints` | On | After final outputs and the terminal marker are saved, remove this run’s `ANALYSIS-*` records, including for a completed all-error batch. The small `PROGRESS` record retains a fingerprint, progress and billing counts for recovery protection. |
| `generateReport` | On | The standalone HTML can include every thumbnail, filename, camera details and product labels. Filtering does not remove other images from the file. Disable to omit HTML and thumbnails. |
| `includeGps` | Off | Opt in only if authorized. Other EXIF fields such as date, camera and lens may still appear in standard mode. Disabling location extraction does not strip the original file. |

In both modes, Apify may retain the original input, upload references, files, logs, Dataset, progress and summaries. During analysis, recovery batches contain provisional rows and hashes, and can include previews in standard mode. Temporary downloads close after processing. If the run stops unexpectedly, recovery batches can remain. Check `PROGRESS.cleaned` for confirmed cleanup. If cleanup failed after delivery, resume the same run to retry cleanup without resending confirmed charges. No cross-run deduplication is promised.

**Keep reports, CSV files and signed links private.** [Apify resource access](https://docs.apify.com/account/collaboration/general-resource-access) allows a signed record link to work without sign-in while the record exists. Use Restricted access, a dedicated upload store and minimum read permissions. Do not include private run URLs in public issues. Sharing a run for support can give its developer access to input and outputs. The viewer stores language preference locally where supported.

**Retention and removal.** [Apify storage rules](https://docs.apify.com/storage) depend on the account plan. Unnamed storage normally expires under that plan. Named storage persists until removed. Check the owning account’s Console for run and storage settings. When no longer needed, the owner can remove the relevant Dataset, key-value records (including INPUT, REPORT.html, SUMMARY, OUTPUT and leftover recovery data) and separately managed uploads, subject to legal obligations. Review the scope first. Removing recovery data prevents safe resumption. Removing cloud records does not recall downloaded files or third-party copies. For access, correction, return, deletion or incident requests, contact the creator through the Creator profile on the Actor listing or [Apify support](https://apify.com/contact) for platform data. Use a private channel and provide only the minimum reference needed.

**URL and file safety.** Downloads and redirects are limited to public HTTP(S) endpoints on ports 80 and 443. Prefer HTTPS. HTTPS downgrades, embedded login details, compressed HTTP responses and more than five redirects are rejected. Use a standard ZIP with stored or deflated entries. Use plain XLSX data without formulas in the imported columns, macros, external links or embedded binaries. Avoid formula-like SKU and variant prefixes. Import untrusted spreadsheet columns as text even when using escaped CSV exports.

Direct URLs with query strings, fragments or parameters are withheld from new result links. Such items use numbered labels. Product recommendations require a reusable URL. The original link can still exist in the input, source system or workbook. Never put secrets in filenames, URL paths, product fields or API inputs. Use privacy mode to suppress filenames and public paths in results.

### Disclaimer and applicable terms

The service provides decision support. Accuracy, availability, security, error-free operation and fitness for a particular use are not guaranteed to the extent permitted by applicable law. The applicable agreement governs warranties, remedies, limitations of liability and data protection obligations. On Apify Store, see the [Standard Actor Contract](https://docs.apify.com/legal/standard-actor-contract) where applicable. This notice supplements the applicable agreement and preserves mandatory rights. It does not replace that agreement or exclude any liability that cannot lawfully be limited.

Before starting a paid run, review the Pricing tab and set a spending limit. Successfully analyzed duplicates and rejected images count. A new run can incur new charges. See Limits and billing below.

## Photography review · v1.6.1

Use the warning menu above search in REPORT.html to review a batch. Open any preview to switch between Original (unmarked preview), Exposure, Thirds, Level, Subject and Detail. The offline viewer uses normalized guides on a preview. It never rotates or edits the input.

- Exposure shows 24 × 16 cells containing at least 10% near-white (red, luminance ≥250), near-black (blue, ≤5) or saturated color (amber, any channel ≥254 outside near-white). Percentages use the analysis raster. Inspect the full frame and estimated subject/background separately. A highlight warning can trigger at 2% of the subject or frame, or at 0.2% of the frame with a concentrated patch. Shadows use 5% or a concentrated 0.5%. A detected product backdrop is excluded from alarms and RGB percentages. Bright reflections and deliberate dark scenes can still trigger review.
- Level estimates roll from long horizontal or vertical lines within 15°. Positive angles are clockwise. Use `rotationCorrectionDeg` for the reverse adjustment. Review starts at 1.5°. Weak or conflicting references can return null. Agreement is a geometric heuristic. A sloping roof can look like a horizon. Left/right vertical divergence ≥4° flags possible perspective distortion.
- Subject marks the estimated foreground or visual saliency center. Thirds distance uses coordinates normalized by width and height. Edge contact is checked for isolated products. Optional `checkHeadroom` defaults to true and estimates clearance above the largest detected frontal face locally. Under 3% prompts review. It does not identify people. Hair, hats and profiles can mislead the estimate. Detail marks strong local edges, not camera AF points.
- `photographyWarnings` and the summary counts `photographyReviewCount` and `photographyWarningCounts` identify areas for manual review. In v1.6.1, clipping warnings can lower the exposure score, which feeds the grade and verdict. Other photography warnings remain advisory. The report filter also includes existing global over/underexposure alerts. Use the dataset for per-region measurements and CSV for key figures. Start a new run for this release. The Actor definition uses 1.6 and the run summary identifies patch 1.6.1.
- The dataset and report CSV retain the original whole-image score as `globalExposureScore`. The displayed `exposureScore` uses the lowest applicable limit or the original score if lower. Highlights cap it at max(82, 96 − highlightClipPct), shadows at max(82, 96 − 0.6 × shadowClipPct), and channel clipping at 96. Limits do not stack. Check your exposure threshold before reusing it.

## Try it · v1.6.1

Check `SUMMARY.releaseVersion` or `OUTPUT.releaseVersion` for the application release. The Actor definition uses `1.6` and the Console assigns a separate build number.

Leave `imageUrls` set to `["example"]` to run four synthetic photos. Open **Image decisions** for per-photo scores or **Visual report** for previews. The sample incurs no image analysis events. The Actor ignores the example marker when you supply real images. Empty API input fails with a message.

For a catalog, choose **E-Commerce** and send candidate main images grouped by SKU and variant. Replace the example URLs with accessible photos you have permission to process.

```json
{
  "mode": "ecommerce",
  "products": [
    {
      "sku": "BAG-10",
      "variantId": "blue",
      "imageUrls": ["https://example.com/blue-front.jpg", "https://example.com/blue-detail.jpg"]
    },
    {
      "sku": "BAG-10",
      "variantId": "red",
      "imageUrl": "https://example.com/red-front.jpg"
    }
  ],
  "generateReport": false
}
```

### Read the shortlist

Read `SUMMARY.products` in the run's default key-value store. A possible result for the first group is shown below.

```json
{
  "sku": "BAG-10",
  "variantId": "blue",
  "suggestedMainUrl": "https://example.com/blue-front.jpg",
  "backupUrls": ["https://example.com/blue-detail.jpg"],
  "reviewReasons": [],
  "needsReview": false
}
```

Only **keep** photos qualify. Higher overall score wins, then sharpness, then input order. `productRank` starts at 1. With no eligible photo the recommendation is null and `needsReview` is true. `reviewReasons` lists issues across the group. Inspect the Dataset for individual decisions. Use the correct variant assignments upstream. The Actor cannot infer a color label, distinguish a front view from a detail view or verify that a photo shows the right product.

**Check `SUMMARY.partial` before automating anything.** A partial run covers only processed photos. Check `stopReason`, `unprocessedSourceCount` and `skippedArchiveImageCount`. `totalRequested` counts known image rows plus unopened sources, each counted once. A ZIP that has not been opened may contain multiple images. Keep your original files and review recommendations before making changes.

## Connect your data

| Input | Format |
| --- | --- |
| `products` | JSON array with `sku`, optional `variantId`, and either `imageUrls` (array) or `imageUrl` (string) |
| `productCsv` | Paste CSV or tab-separated Excel cells including headers `sku,variantId,imageUrl`. Use one URL per line. |
| `productWorkbook` | Upload one macro-free `.xlsx` or pass its HTTP(S) URL. Put `sku`, `imageUrl` and optional `variantId` in row 1 of the first sheet, within the first 32 columns. Use plain values, one photo per row. Format SKU codes as text to keep leading zeros. Up to 1,000 data rows, 5 MiB downloaded, 32 MiB expanded and 500 archive entries. |
| `datasetId` | ID of an accessible Apify dataset with the same fields as products. The run needs read access. |
| `imageUrls` | Direct HTTP(S) image or ZIP URLs for general audits. These share an ungrouped comparison pool. |
| `uploadedFiles` | Local JPEG, PNG, WebP, TIFF, BMP or ZIP via Apify's file picker |

Inputs are combined. Avoid sending the same image through multiple inputs. Each successfully analyzed occurrence counts separately. ZIPs belong in uploads or plain URLs. File labels and archive paths go to `SUMMARY.fileResults`. Only directly supplied image URLs appear in `keepUrls`, `reviewUrls`, `rejectUrls` and `bestInDuplicateGroupUrls`.

### n8n review workflow

1. Download the raw [workflow JSON](https://github.com/pw0501/photo-quality-culling-api/blob/main/workflows/photo-review.json) and choose **Import from File** in n8n.
2. Replace the sample row with your own data or connect a feed returning the same fields. The manual workflow blocks the placeholder and accepts up to 50 photos per batch.
3. In **Run Apify photo audit**, verify the Actor ID and that the default build contains v1.6. Select a Header Auth credential with name `Authorization` and value `Bearer <APIFY_TOKEN>`. Keep credentials out of the JSON.
4. Start with a small batch you are willing to pay for. The synchronous endpoint reads `OUTPUT`, a copy of `SUMMARY`. Partial and demo results stop the workflow. Download the CSV from the final node and review candidates before publishing. On timeout check the run in Apify before retrying to avoid duplicate charges.

## Interpret the checks

In v1.6, a colored border is informational by default. The blue label has no penalty. Green indicates passed checks, amber marks items to review and red highlights focus, exposure or file errors. Quality scores retain a continuous resolution component. Listing rules never subtract points. A failed rule sends an otherwise eligible image to review. Check `complianceStatus`, `complianceIssues` and `qualityIssues` in each successful Dataset row.

The input form offers three independent switches. For a catalog requiring all three checks, include the following fields alongside your sources.

```json
{
  "requireWhiteBackground": true,
  "requireMinimumResolution": true,
  "requireProductFill": true,
  "minProductFillPct": 75
}
```

For API compatibility, omitting the dimensions switch still enforces positive width or height limits and strict mode dimensions. Omitting the fill switch honors a positive span threshold. Explicit false disables the corresponding requirement. Enable the white switch explicitly when migrating from v1.2.

| Mode | Default blur threshold | Dimensions when enabled |
| --- | --- | --- |
| general (default) | 36 | 1000 × 1000 |
| ecommerce | 42 | 1000 × 1000 |
| strict | 48 | 1920 × 1080 |

Use positive `minSharpness`, `minWidth` and `minHeight` to override preset defaults. Set `minExposureScore` to add an exposure score floor (default 0) and `maxNoiseLevel` to change the noise limit (default 45). Test thresholds on representative photos before automating decisions.

In ecommerce mode the outer 5% of the frame is checked for near-white pixels. By default at least 85% (`minWhiteBackgroundPct`) must have all RGB channels at or above 240 (`whiteMinRgb`). The subject estimate separates light background connected to the edges from the foreground, retaining enclosed white details. Check `exposureScope` for estimated subject, frame or uncertain exposure. Histograms always cover the frame.

- `subjectAreaPct` estimates foreground pixel coverage. `subjectBoxPct` measures the bounding rectangle as a percentage of frame area.
- `productFillPct` is the larger of relative width and relative height. A box 80% wide and 50% tall gives 80% fill and 40% box area. Set `minProductFillPct` above 0 to flag small or unavailable estimates. When enabled, zero selects 75%.
- Pale subjects, shadows, crops and busy backgrounds can distort these estimates. Inspect uncertain results manually. These heuristics cannot guarantee marketplace approval.

Identical file bytes share a `sha256` across the run, even across SKUs. `identicalFileCount` includes the first copy. Later occurrences have `isExactDuplicate: true` and contribute to `SUMMARY.exactDuplicateCount`. This does not delete files or change billing. Re-encoding can change the hash.

Near duplicates use a 64-bit grayscale dHash plus color checks within each SKU and variant. `duplicateThreshold` defaults to 8. Zero requires identical hashes, which may still describe different images. Use `detectDuplicates: false` to disable grouping.

Open the standalone report and select a status count to filter the contact sheet. Photos fit their frames by default. Use Fill to crop the grid temporarily, or open a photo for an uncropped view. Choose compact, standard or large tiles. Expand Details on one photo or Analysis on the toolbar to compare all visible photos. Preview long edges are capped at 640 px for the first 60 entries, 384 px through entry 180 and 192 px thereafter to limit report memory. The original files are unchanged.

**Make a manual shortlist.** Select photos on their cards or press `P` in the full preview. Use the arrow keys to move between previews. Picks stay selected across pages, filters and sorting. Open **Review picks** to compare scores and toggle choices. Deselected photos stay visible in the comparison until you press **Done**, so you can restore them.

**Export before closing or reloading.** The report only keeps picks in memory. **Selected CSV** saves the selected rows in selection order, including picks hidden by filters. **Export all CSV** saves the full report in input order. **Copy keep list** uses the automated verdicts. Your choices do not change the verdicts, source files or Apify dataset.

The optional report includes pages of 12, 24 or 48 cards with up to 1,000 embedded previews per run, color analysis, editing suggestions and English, Traditional Chinese, Simplified Chinese and Japanese controls. Search and sorting cover all pages. The standalone file still includes the entire batch. Set `generateReport: false` to skip thumbnails and HTML. The report link is only available for runs that generate it. GPS extraction is off unless `includeGps` is true. Treat output URLs, previews and EXIF as private.

## Upload troubleshooting

Use the upload picker for private Apify files. Under Limited permissions, select the matching **Private upload stores (read only)** entry for each restricted upload. The ID is between `/key-value-stores/` and `/records/` in the upload URL. The [Apify storage picker](https://docs.apify.com/actors/development/permissions) grants read access to the selected store for this run. Use a dedicated store containing only the files you intend to analyze. No API token belongs in the input. The source dataset picker also requests read access only. The Actor uses the run token only for direct HTTPS Apify record uploads, including workbooks. If access is denied, check the storage permissions and reselect the file. Keep private images private. An all-error batch fails after saving diagnostics. Mixed batches can complete with errors. Check `errorCount`, `partial` and `analyzedCount`. Only successfully analyzed photos enter the verdict percentages. No analyses means N/A.

## Large batches and recovery

The JPEG decoder requests a reduced raster before pixel loading and orientation correction. Output dimensions and SHA-256 still describe the original image (dimensions account for orientation). The photographic score can shift slightly with the decoder. A memory check can skip exceptionally large images. Other codecs may need full decoding. Preview size varies with batch position. For large jobs, start with a single archive and set `maxConcurrency` to 1. Split large catalogs across ZIPs under the per-file limits. Allow enough time for every batch.

- Check `PROGRESS` in the run's default key-value store. Every 10 processed rows the Actor saves provisional results and previews under `ANALYSIS-0000`, `ANALYSIS-0001`, etc. The progress record includes process RSS, the current archive's remaining count and estimated seconds. Estimates exclude future archives, global ranking and export. Treat checkpoint records as private until cleanup finishes. They can contain filenames, URLs, EXIF and previews.
- For an interrupted analysis, resume the **same run** with its original input, storage and code. During analysis the Actor downloads sources again and checks saved file hashes before skipping completed work. Keep sources accessible and unchanged. Up to nine unsaved rows may need recomputation. A fresh run has independent storage and may charge again. A completed partial run caused by a budget limit is final.
- After global ranking, the Actor publishes up to 25 rows per batch. Confirmed batches are skipped on recovery. If `PROGRESS.pending` remains set after termination, automatic recovery stops. Check Dataset rows and event receipts before any manual retry. Dataset writes and billing are separate from checkpoint updates, so exactly-once delivery cannot be guaranteed across network failures or separate runs.
- Run `python -m pytest -q` for regression checks. The GitHub Actions load tests use 24 MP generated JPEGs, a local HTTP transport, simulated storage, real ZIP extraction and the HTML report. Their elapsed times include image generation and do not predict Apify costs.

## Limits and billing

- Up to 1,000 source URLs and 1,000 processed image rows per run. Downloads stream to temporary disk. Set `maxDownloadMiB` from 1 to 2048 (default 2048). Allow enough disk and time for your batch. Each image is capped at 50 MiB. Use ordinary ZIP with up to 1,000 supported photos totaling at most 3 GiB expanded, at most 4,096 entries and a 4 MiB directory. ZIP64 and encrypted files are unsupported. Watch the log for remaining image counts. Use `maxConcurrency: 1` for large files.
- With pay-per-event pricing, `image-analyzed` applies to successfully analyzed photos, including rejected photos and duplicates. Failed downloads, unreadable files and the built-in demo incur no image events. A separate start fee may apply. Check the Pricing tab before running.
- Before publishing, configure `image-analyzed` and disable automatic `apify-default-dataset-item` billing. The Actor stops on conflicting paid row pricing. Validate the default build, sample output, spending limit and event receipts in Apify Console.
- For local testing use Python 3.12. Run `python -m pip install -r requirements.txt pytest`, then `python -m pytest -q`. To smoke-test the Actor, save `{"imageUrls":["example"]}` to `storage/key_value_stores/default/INPUT.json` and run `python -m src`.
