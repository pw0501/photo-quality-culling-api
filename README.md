# Product Image QA & Best Photo Picker by SKU

Choose a main photo for each product variant, keep backup URLs, and flag images that need a second look. Send product rows, image URLs, uploaded files or a ZIP. Get an Apify Dataset, a JSON shortlist and an optional multilingual HTML report. Image analysis runs inside the Actor using Pillow and NumPy.

## Try it · v1.2.1

This patch fixes validation of the three Apify output links. Check `SUMMARY.releaseVersion` or `OUTPUT.releaseVersion` for the application release. The Actor definition uses `1.2` and the Console assigns a separate build number.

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
3. In **Run Apify photo audit**, verify the Actor ID and that the default build contains v1.2.1. Select a Header Auth credential with name `Authorization` and value `Bearer <APIFY_TOKEN>`. Keep credentials out of the JSON.
4. Start with a small batch you are willing to pay for. The synchronous endpoint reads `OUTPUT`, a copy of `SUMMARY`. Partial and demo results stop the workflow. Download the CSV from the final node and review candidates before publishing. On timeout check the run in Apify before retrying to avoid duplicate charges.

## Interpret the checks

| Mode | Default blur threshold | Default minimum width × height |
| --- | --- | --- |
| general (default) | 36 | none |
| ecommerce | 42 | 1000 × 1000 |
| strict | 48 | 1920 × 1080 |

Use positive `minSharpness`, `minWidth` and `minHeight` to override preset defaults. Set `minExposureScore` to add an exposure score floor (default 0) and `maxNoiseLevel` to change the noise limit (default 45). Test thresholds on representative photos before automating decisions.

In ecommerce mode the outer 5% of the frame is checked for near-white pixels. By default at least 85% (`minWhiteBackgroundPct`) must have all RGB channels at or above 240 (`whiteMinRgb`). The subject estimate separates light background connected to the edges from the foreground, retaining enclosed white details. Check `exposureScope` for estimated subject, frame or uncertain exposure. Histograms always cover the frame.

- `subjectAreaPct` estimates foreground pixel coverage. `subjectBoxPct` measures the bounding rectangle as a percentage of frame area.
- `productFillPct` is the larger of relative width and relative height. A box 80% wide and 50% tall gives 80% fill and 40% box area. Set `minProductFillPct` above 0 to flag small or unavailable estimates. The default 0 disables this extra check.
- Pale subjects, shadows, crops and busy backgrounds can distort these estimates. Inspect uncertain results manually. These heuristics cannot guarantee marketplace approval.

Identical file bytes share a `sha256` across the run, even across SKUs. `identicalFileCount` includes the first copy. Later occurrences have `isExactDuplicate: true` and contribute to `SUMMARY.exactDuplicateCount`. This does not delete files or change billing. Re-encoding can change the hash.

Near duplicates use a 64-bit grayscale dHash plus color checks within each SKU and variant. `duplicateThreshold` defaults to 8. Zero requires identical hashes, which may still describe different images. Use `detectDuplicates: false` to disable grouping.

The optional report includes pages of 12, 24 or 48 cards with up to 1,000 embedded previews per run, color analysis, editing suggestions and English, Traditional Chinese, Simplified Chinese and Japanese controls. Search and sorting cover all pages. The standalone file still includes the entire batch. Set `generateReport: false` to skip thumbnails and HTML. The report link is only available for runs that generate it. GPS extraction is off unless `includeGps` is true. Treat output URLs, previews and EXIF as private.

## Limits and billing

- Up to 1,000 source URLs and 1,000 processed image rows per run. Each download is limited to 200 MiB, each image to 50 MiB and each archive to 500 supported images totaling at most 512 MiB expanded. Use `maxConcurrency: 1` for large files.
- With pay-per-event pricing, `image-analyzed` applies to successfully analyzed photos, including rejected photos and duplicates. Failed downloads, unreadable files and the built-in demo incur no image events. A separate start fee may apply. Check the Pricing tab before running.
- Before publishing, configure `image-analyzed` and disable automatic `apify-default-dataset-item` billing. The Actor stops on conflicting paid row pricing. Validate the default build, sample output, spending limit and event receipts in Apify Console.
- For local testing use Python 3.12. Run `python -m pip install -r requirements.txt pytest`, then `python -m pytest -q`. To smoke-test the Actor, save `{"imageUrls":["example"]}` to `storage/key_value_stores/default/INPUT.json` and run `python -m src`.
