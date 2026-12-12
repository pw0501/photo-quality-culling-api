# Product Image QA & Best Photo Picker by SKU

Choose a main photo for each product variant, keep backup URLs, and flag images that need a second look. Send product rows, image URLs, uploaded files or a ZIP. Get an Apify Dataset, a JSON shortlist and an optional multilingual HTML report. Image analysis runs inside the Actor using Pillow and NumPy.

## Try it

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
| `productCsv` | Paste CSV or tab-separated Excel cells including headers `sku,variantId,imageUrl`. Use one URL per line. Export spreadsheets to CSV before use. |
| `datasetId` | ID of an accessible Apify dataset with the same fields as products. The run needs read access. |
| `imageUrls` | Direct HTTP(S) image or ZIP URLs for general audits. These share an ungrouped comparison pool. |
| `uploadedFiles` | Local JPEG, PNG, WebP, TIFF, BMP or ZIP via Apify's file picker |

Inputs are combined. Avoid sending the same image through multiple inputs. Each successfully analyzed occurrence counts separately. ZIPs belong in uploads or plain URLs. File labels and archive paths go to `SUMMARY.fileResults`. Only directly supplied image URLs appear in `keepUrls`, `reviewUrls`, `rejectUrls` and `bestInDuplicateGroupUrls`.

### n8n example

1. Read product rows from a spreadsheet or product feed. In a **Code** node, use **Run Once for All Items** with the mapping below. Each input item should already have its own candidate URLs.
2. Pass the resulting JSON to **Run Actor** and wait for completion. From the run's default key-value store, read the record named `SUMMARY`.
3. Use an **IF** node to send partial runs for review. Otherwise split `products` into items. Write `sku`, `variantId`, `suggestedMainUrl` and `needsReview` to a review sheet. Preserve existing published images.

```js
const products = $input.all().map(({ json }) => ({
  sku: json.sku,
  variantId: json.variantId,
  imageUrls: json.imageUrls ?? [json.imageUrl]
}))
return [{ json: { products, mode: 'ecommerce', generateReport: false } }]
```

## Interpret the checks

| Mode | Default blur threshold | Default minimum width × height |
| --- | --- | --- |
| general (default) | 36 | none |
| ecommerce | 42 | 1000 × 1000 |
| strict | 48 | 1920 × 1080 |

Set positive `minSharpness`, `minWidth` or `minHeight` to override the defaults. Sharpness, exposure, noise, composition and color are heuristics. The ecommerce preset checks the outer 5% of the image. At least 85% of those pixels must have each RGB channel at 240 or above. This is a near-white border precheck. It does not measure product fill or guarantee marketplace approval. For a near-white border, exposure uses non-white pixels. Very light subjects can be ambiguous. Check `exposureScope` and the original image. The histogram covers the full frame.

Near duplicates use a 64-bit grayscale dHash plus color checks within each SKU and variant. `duplicateThreshold` defaults to 8. Zero requires identical hashes, which may still describe different images. Use `detectDuplicates: false` to disable grouping.

The optional report includes up to 120 preview images, color analysis, editing suggestions and English, Traditional Chinese, Simplified Chinese and Japanese controls. Set `generateReport: false` to skip thumbnails and HTML. The report link is only available for runs that generate it. GPS extraction is off unless `includeGps` is true. Treat output URLs, previews and EXIF as private.

## Limits and billing

- Up to 1,000 source URLs and 1,000 processed image rows per run. Each download is limited to 200 MiB, each image to 50 MiB and each archive to 500 supported images totaling at most 512 MiB expanded. Use `maxConcurrency: 1` for large files.
- With pay-per-event pricing, `image-analyzed` applies to successfully analyzed photos, including rejected photos and duplicates. Failed downloads, unreadable files and the built-in demo incur no image events. A separate start fee may apply. Check the Pricing tab before running.
- Before publishing, configure `image-analyzed` and disable automatic `apify-default-dataset-item` billing. The Actor stops on conflicting paid row pricing. Validate the default build, sample output, spending limit and event receipts in Apify Console.
- For local testing use Python 3.12. Run `python -m pip install -r requirements.txt pytest`, then `python -m pytest -q`. To smoke-test the Actor, save `{"imageUrls":["example"]}` to `storage/key_value_stores/default/INPUT.json` and run `python -m src`.
