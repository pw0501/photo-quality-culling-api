# Photo Quality, Blur & Exposure Analyzer (Bulk Image Audit & Culling API)

Automatically audit and cull batches of photos in seconds. Detect **blurry or out-of-focus shots**, **overexposed/underexposed images**, **sensor noise**, **dominant color palettes**, **e-commerce pure-white background compliance**, and **near-duplicate burst shots** — returning flat, deterministic JSON ready for photography workflows, e-commerce QA pipelines, n8n/Make/Zapier automations, and AI Agents (via **Apify MCP**).

---

## Why Use This Actor?

- **Zero External API Dependencies**: Pure, deterministic computer-vision math (`NumPy` + `Pillow`) running locally inside the Apify container. Fast, private, and never breaks from third-party rate limits.
- **Automated Photo Culling**: Every image receives a calibrated `overallScore` (`0–100`), machine-readable `issues` flags, and a clear `verdict` (`keep`, `review`, or `reject`).
- **Near-Duplicate Burst Grouping**: Uses 64-bit perceptual hashing (`dHash`) to cluster similar burst photos and automatically flags the sharpest, highest-scoring shot as `isBestInGroup: true`.
- **E-Commerce Marketplace QA Mode**: Switch `mode` to `ecommerce` to enforce minimum `1000×1000` resolution and pure-white border background checks (`whiteBackgroundPct` / `isWhiteBackground`) for Amazon, Shopify, and marketplace listings.
- **Fair Pay-Per-Event Pricing**: You are only charged for successfully analyzed images (`image-analyzed`). Broken URLs or unreadable files are never charged.

---

## 30-Second Quickstart

Leave `imageUrls` as `["example"]` (the default) and click **Start**. The Actor runs 4 built-in sample photos (sharp, near-duplicate burst, blurry, and overexposed) and outputs a complete audit in ~2 seconds.

### Example Input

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

### Example Output Item

```json
{
  "url": "example://sharp-well-exposed.jpg",
  "status": "ok",
  "verdict": "keep",
  "overallScore": 87.4,
  "issues": [],
  "width": 1200,
  "height": 800,
  "megapixels": 0.96,
  "aspectRatio": 1.5,
  "orientation": "landscape",
  "format": "JPEG",
  "fileSizeBytes": 142310,
  "sharpnessScore": 78.2,
  "isBlurry": false,
  "laplacianVariance": 612.4,
  "tenengradMean": 54.8,
  "exposureScore": 100.0,
  "exposureStatus": "well_exposed",
  "brightnessMean": 124.6,
  "contrastStd": 52.3,
  "highlightClipPct": 0.12,
  "shadowClipPct": 0.0,
  "noiseLevel": 5.2,
  "colorfulnessScore": 48.7,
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
  "error": null
}
```

A batch-level `SUMMARY` object (`keptCount`, `reviewCount`, `rejectedCount`, `duplicateGroupsCount`, `averageOverallScore`) is also saved to the default Key-Value Store.

---

## Use Cases

- **Photographers & Studios**: Automatically filter out blurry, misfocused, and redundant burst photos before editing.
- **E-Commerce & Marketplaces**: Audit supplier or UGC product photos for resolution, sharpness, lighting, and white-background compliance before publishing.
- **AI Agents & Content Pipelines (MCP)**: Connect via Apify MCP so your AI agent can inspect generated or scraped images and reject low-quality visuals automatically.
- **Real Estate & Automotive Listings**: Flag dark, overexposed, or shaky listing photos in bulk.

---

## Using with AI Agents (Apify MCP)

Add this Actor to your MCP client via `https://mcp.apify.com` and prompt:
> *"Audit these 20 product photo URLs in `ecommerce` mode, return only images with `verdict: keep`, and list which ones failed the white-background or sharpness check."*

---

## Audit Modes

| Mode | Blur Threshold | Default Min Resolution | White Background Check |
| :--- | :--- | :--- | :--- |
| `general` | `sharpnessScore < 35` | None (customizable) | Reported only |
| `ecommerce` | `sharpnessScore < 42` | `1000 × 1000 px` | Enforced (`>= 85%` border white) |
| `strict` | `sharpnessScore < 48` | `1920 × 1080 px` | Reported only |
