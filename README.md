# Photo Quality, Blur, EXIF & Exposure Analyzer (Bulk Image Audit & Culling API)

Audit and cull hundreds of photos automatically in seconds — with **zero external AI API latency**.

Detect **blurry / out-of-focus shots**, **overexposed & underexposed photos**, **sensor noise**, **dominant hex color palettes**, **camera EXIF & GPS metadata**, **e-commerce pure-white background compliance**, and **near-duplicate burst clusters** — plus get an interactive **`REPORT.html` visual dashboard** and ready-to-use `keepUrls` / `rejectUrls` lists for **n8n, Make, Zapier, Python, and AI Agents (Apify MCP)**.

---

## Key Capabilities

| Feature | What You Get |
| :--- | :--- |
| **Blur & Sharpness Detection** | Resolution-normalized `sharpnessScore` (`0–100`), `isBlurry`, Laplacian variance & Tenengrad gradient |
| **Exposure & Dynamic Range** | `exposureScore`, `exposureStatus` (`well_exposed` / `overexposed` / `underexposed` / `low_contrast`), highlight & shadow clipping % |
| **Near-Duplicate Burst Culling** | 64-bit `dHash` clustering (`duplicateGroupId`) that automatically picks the sharpest shot (`isBestInGroup: true`) |
| **Camera EXIF & GPS** | `cameraMake`, `cameraModel`, `lensModel`, `iso`, `fNumber`, `shutterSpeed`, `focalLengthMm`, `dateTaken`, `hasGps`, `gpsLatitude`, `gpsLongitude` |
| **E-Commerce Marketplace QA** | Pure-white border check (`whiteBackgroundPct`, `isWhiteBackground`) + `1000×1000` minimum resolution enforcement |
| **Color Palette & Temperature** | Top 5 dominant hex colors with percentages, colorfulness score, and `warm` / `neutral` / `cool` tone |
| **Direct Upload or URLs** | Upload local photos or a `.zip` photoshoot archive directly in the UI, or pass HTTP/HTTPS image URLs via API/MCP |
| **Interactive Visual Report** | Self-contained **`REPORT.html`** with preview thumbnails, 6 sub-score bars, actionable recommendations & live **EN / 繁中 / 简中 / 日本語** language switcher |
| **Workflow-Ready Summary** | `SUMMARY` JSON with pre-sorted `keepUrls`, `reviewUrls`, `rejectUrls`, and `bestInDuplicateGroupUrls` |

---

## 30-Second Quickstart

- **Upload your own photos**: Click **Upload Photos or ZIP Archive** in the Input tab to upload JPEGs/PNGs/WebPs (or a `.zip` folder of an entire shoot) and click **Start**.
- **Or try built-in samples**: Leave `imageUrls` as `["example"]` and click **Start** to audit 4 sample photos in **~4 seconds**.

You will get:
1. **Dataset**: One structured JSON/CSV row per image (6 sub-scores + EXIF + recommendations).
2. **Key-Value Store → `REPORT.html`**: Interactive visual quality report with thumbnails & 4-language toggle.
3. **Key-Value Store → `SUMMARY`**: Batch KPIs + ready-to-use `keepUrls` / `rejectUrls` arrays.

---

## Example Input

```json
{
  "imageUrls": [
    "https://example.com/shoot/img_001.jpg",
    "https://example.com/shoot/img_002.jpg",
    "https://example.com/shoot/img_003.jpg"
  ],
  "mode": "general",
  "detectDuplicates": true,
  "extractColors": true,
  "maxConcurrency": 8
}
```

### Audit Modes

| Mode | Blur Threshold | Default Min Resolution | White Background Check |
| :--- | :--- | :--- | :--- |
| `general` | `sharpnessScore < 35` | None (customizable) | Reported only |
| `ecommerce` | `sharpnessScore < 42` | `1000 × 1000 px` | Enforced (`>= 85%` border white) |
| `strict` | `sharpnessScore < 48` | `1920 × 1080 px` | Reported only |

---

## Example Output (Dataset Item)

```json
{
  "url": "example://sharp-well-exposed.jpg",
  "status": "ok",
  "verdict": "keep",
  "overallScore": 95.6,
  "issues": [],
  "width": 1200,
  "height": 800,
  "megapixels": 0.96,
  "aspectRatio": 1.5,
  "orientation": "landscape",
  "format": "JPEG",
  "sharpnessScore": 91.5,
  "isBlurry": false,
  "exposureScore": 100.0,
  "exposureStatus": "well_exposed",
  "noiseLevel": 4.8,
  "colorTemperature": "neutral",
  "dominantColors": [
    { "hex": "#4E6884", "percentage": 31.4 },
    { "hex": "#28364E", "percentage": 24.8 }
  ],
  "whiteBackgroundPct": 0.0,
  "isWhiteBackground": false,
  "perceptualHash": "9a3c4d6e7120b8f1",
  "duplicateGroupId": "dup-001",
  "isBestInGroup": true,
  "cameraMake": "Sony",
  "cameraModel": "ILCE-7M4",
  "lensModel": "FE 35mm F1.4 GM",
  "iso": 100,
  "fNumber": 2.8,
  "shutterSpeed": "1/500s",
  "focalLengthMm": 35.0,
  "dateTaken": "2026:10:15 14:22:08",
  "hasGps": false,
  "error": null
}
```

---

## Use Cases & Integrations

- **Photographers & Studios**: Cull 500+ burst shots down to the sharpest, best-exposed keepers automatically.
- **E-Commerce & Marketplaces (Amazon / Shopify)**: Validate supplier photos for resolution, crispness, lighting, and white background compliance before upload.
- **n8n / Make / Zapier**: Read `SUMMARY.keepUrls` directly to forward only passing images to your CMS, Slack, or Google Drive.
- **AI Agents (Apify MCP)**: Let Claude, Cursor, or custom AI agents inspect scraped or AI-generated images and reject blurry or low-quality visuals automatically.

### Fair Pay-Per-Event Pricing

You are only charged for successfully analyzed images (`image-analyzed`). Broken links or unreadable files are **never charged**.
