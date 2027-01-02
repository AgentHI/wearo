# Wearo blouse pre-catalogue

This folder defines the full 40,320-structure blouse pre-catalogue for Wearo.

These pre-catalogue records and their generated images are shared discovery content for all business workspaces. Boutique-specific Design Studio results must be created through the authenticated business API; they are tenant-scoped and are not added to this shared pre-catalogue.

The generator creates one record per structural design combination. It does not multiply records by colour or finish. Each record receives one independently assigned deterministic-random dominant cloth colour selected from a pool of 60 elegant colours and one independently assigned embroidery choice from the Design Studio options, so the catalogue variety remains driven by blouse construction while the visual treatments vary. A blouse never uses colour blocking or a multi-colour cloth palette. Body-type and personality fields are intentionally absent from this first version.

The catalogue contains every structural cross-product of 12 silhouette families, 14 necklines, 15 sleeve styles, and 16 back constructions: `12 × 14 × 15 × 16 = 40,320`. Colour and finish are attributes on each design, not additional combinations. The ordering starts with different silhouette families so the first review batch is not visually repetitive.

## Generate the catalogue

```bash
python -m blouse_catalogue.generate_catalogue
```

The generated JSON is written to `blouse_catalogue/generated/blouse_catalogue.json` by default. Generated output is intentionally not committed; the same deterministic command can recreate it during seed/import work.

The records retain five catalogue-group labels for browsing metadata: classic and everyday, silk and heritage, festive and embroidered, wedding and bridal, and contemporary and statement.

Each record stores silhouette, neckline, sleeve, back, one embroidery/finish choice, recommended fabric families, one dominant cloth colour, matched thread colours, search terms, approval state, image state, and a 100-item generation batch. `image_state` is the generation flag: `NOT_GENERATED`, `GENERATING`, `READY`, or `FAILED`.

## Generate catalogue images

Run the database migration first, then configure `WEARO_DATABASE_URL`, `WEARO_OPENAI_API_KEY`, `WEARO_PRIVATE_STORAGE_BACKEND=S3`, `WEARO_PRIVATE_STORAGE_BUCKET`, and an AWS region. The image pipeline uses `gpt-image-2.6-sunburst` by default and makes one four-panel image containing front, back, side, and close-up detail views.

```bash
python -m blouse_catalogue.generate_images --batch-size 100
```

The pipeline seeds all 40,320 metadata rows into the database, then selects the earliest rows whose `image_state` is `NOT_GENERATED` or `FAILED`. It atomically marks the selected rows `GENERATING`, makes one OpenAI image-edit call per blouse, uploads the composite sheet, and updates each row to `READY` or `FAILED`. The next run resumes from the database status rather than relying on approval order. `--limit 10` is useful for a small test run. Each model code has one current database row and one current S3 object; regeneration replaces that row/object instead of keeping blouse versions. Use `--force --limit 10` to replace the earliest generated rows in place, or use `--clear` to delete the entire catalogue and its referenced private S3 objects before starting again. S3 objects remain private; serving an image to a browser should use a short-lived presigned URL rather than storing an expiring URL in the database.

When a composite sheet reaches `READY`, the catalogue item is automatically marked `APPROVED` and becomes available in the business catalogue. Migration `20270102_0121` backfills this approval for existing ready sheets.

By default the model reference is `apps/web/public/tryon-assets/blouse/lotus-muse.webp`. Override it with `WEARO_BLOUSE_MODEL_IMAGE=/absolute/path/to/model.webp` or `--model-image /absolute/path/to/model.webp`. The reference should show an adult Wearo model; the generated sheet keeps that model consistent while replacing only the blouse.

## Temporary review UI

The review service is deliberately separate from the main Wearo API and reads/writes only `blouse_catalogue_items` and `blouse_catalogue_images`. Keep it bound to localhost while reviewing. Each ready card shows the Wearo model wearing the same generated blouse from the front, back, side, and close-up detail views. The review UI supports a model-number range, so entering `450` to `550` browses `BL-0450` through `BL-0550` while retaining pagination and other filters.

```bash
python -m blouse_catalogue.review_server
```

Open `http://127.0.0.1:8791`. The UI supports catalogue search, natural-language filter hints, theme/design filters, multi-view image browsing, approval, regeneration reset, and deletion. Run the image script again to claim and generate the next pending database batch.

For production browsing, keep the service private and disable mutations:

```bash
UV_CACHE_DIR=.uv-cache uv run python -m blouse_catalogue.review_server \
  --host 127.0.0.1 --port 8791 --read-only
```

From your workstation, create an SSH tunnel to the production VM and open the local URL:

```bash
ssh -N -L 8791:127.0.0.1:8791 deploy@YOUR_PRODUCTION_HOST
```

Then browse `http://127.0.0.1:8791`. Do not bind this temporary service to `0.0.0.0` or expose its port through a public load balancer. The read-only mode hides mutation controls and rejects approval, regeneration, deletion, and clear requests server-side.

The same range is available through the API:

```bash
curl -s 'http://127.0.0.1:8791/api/items?model_start=450&model_end=550&limit=100' | jq '{total, items: [.items[].model_code]}'
```

To allow image generation from the UI while keeping approval, regeneration, deletion, and clear actions disabled, start it with `--allow-generation` in the background:

```bash
nohup env UV_CACHE_DIR=.uv-cache uv run python -m blouse_catalogue.review_server \
  --host 127.0.0.1 --port 8791 --read-only --allow-generation \
  > /tmp/wearo-catalogue-review.log 2>&1 &
```

The UI accepts a count from 1 to 1,000. Clicking **Generate images** starts `generate_images` as a background job; the next pending rows are claimed from the database across generation groups, and the UI polls progress. Only one generation job can run at a time. Check the log with `tail -f /tmp/wearo-catalogue-review.log`.

To remove all catalogue metadata and referenced images:

```bash
python -m blouse_catalogue.generate_images --clear
```

The reset requires `s3:DeleteObject`. When the user also has version-listing permissions, the S3 backend removes every version and delete marker; otherwise it falls back to deleting the current object, which is sufficient for the catalogue’s single current object per model code.

The taxonomy is informed by recurring Indian blouse design references covering necklines, sleeves, backs, corset silhouettes, zari, zardozi, Aari/maggam, sequins, mirror work, pearl work, and thread embroidery:

- https://www.dialnfashion.com/blog/celebrity-fashion/saree-blouse-designs/
- https://kizmitdesigns.in/collections/hand-embroidered-designer-blouses-for-sarees-lehengas
- https://www.azafashions.com/blog/aari-work-blouse-designs-sarees-lehengas/
- https://southindiafashion.com/guides/blouse-back-neck-designs
