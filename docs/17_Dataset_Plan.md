# 17. Dataset Plan: FridgeASSIST 2.0
*Checked against source pages on 19 Sep 2026. Sizes as published. "Licence" must be verified by you (common standard C2).*

## 1. Selection logic
FridgeASSIST needs: (1) fridge/shelf scenes for item detection, (2) per-item fresh/spoiled labels for produce, (3) a broad produce identity taxonomy, and (4) authoritative shelf-life numbers. No dataset covers all four; v1's mistake was training on 10 seed photos augmented into 1,000 with a random split. v2 fixes this with real datasets, honest splits, and a field set.

## 2. Chosen datasets: exact links, role, reasoning

| ID | Dataset | Exact link | Size (published) | Role | Why chosen | Caveats |
|---|---|---|---|---|---|---|
| D1 | **Fresh and Stale Classification** (Kalluri, 2018, the original "fruits fresh/rotten" set) | https://www.kaggle.com/datasets/sriramr/fruits-fresh-and-rotten-for-classification | ≈13,599 images: apples, bananas, oranges × fresh/rotten (train ≈10,901 / test ≈2,698 per the original split) | **Primary fresh/spoiled training data** for 3 seed classes | Most-cited public fresh/rotten fruit set; has a pre-defined test split (use it — do not re-random-split) | Only 3 fruit types; studio-ish backgrounds; some duplicate-looking frames per fruit (burst photography) — dedup by pHash regardless |
| D2 | **An extensive dataset for successful recognition of fresh and rotten fruits and vegetables** (Sultana et al., Mendeley Data) | https://data.mendeley.com/datasets/bdd69gyhv8/1 (also mirrored on Kaggle, e.g. "Fruit and Vegetable Disease (Healthy vs Rotten)") | Documented in the paper as a large multi-fruit/vegetable fresh/rotten set (tens of thousands of images across many produce types) | **Extends produce coverage** beyond apple/banana/orange (adds e.g. tomato, potato, cucumber, capsicum-type items) | Broadest published fresh/rotten produce set; peer-reviewed data descriptor | Verify exact class list/counts on the page at download time; likely also studio/lab photography |
| D3 | **Fruits-360** | https://www.kaggle.com/datasets/moltean/fruits (canonical source; paper: Mureșan & Oltean 2018) | 90,000+ images, 131+ fruit/vegetable classes, white background, fixed rotation rig | **Pretraining only** for the item-identification head (broad class vocabulary) | Largest clean produce-identity taxonomy; good for transfer learning the "what is this" head | White background only — never use alone for freshness (no ripeness/spoilage variation); heavy synthetic rotation, so treat as pretraining, not final eval |
| D4 | **GroceryStoreDataset** (Klasson et al., WACV 2019) | https://github.com/marcusklasson/GroceryStoreDataset | 5,421 natural images, 81 fine-grained classes (42 fruit/veg, 43 packaged) with per-image origin/nutrition metadata | **Real-world (non-studio) produce images** for identification + domain adaptation | Photographed in actual grocery stores, not a lightbox — closer to the household setting than D1/D3 | No freshness labels; identity/detection use only |
| D5 | **Fridge/Refrigerator contents** (Roboflow Universe; e.g. "fridge object detection" projects) | https://universe.roboflow.com/search?q=fridge (search and pick a project with a permissive licence and CC0/food items) | Varies by project (typically hundreds to a few thousand images) | **I-Det: shelf/fridge item detector** pretraining | Only public source of actual fridge-interior photos with boxes | Quality/licence varies per project — verify each one individually before use; likely needs your own field-set fine-tuning regardless |
| D6 | **USDA FSIS FoodKeeper Data** | https://www.fsis.usda.gov/shared/data/EN/foodkeeper.json (JSON) · https://www.fsis.usda.gov/shared/data/EN/FoodKeeper-Data.xls (Excel) · catalog page: https://catalog.data.gov/dataset/fsis-foodkeeper-data | ~300+ food/beverage entries with pantry/fridge/freezer windows, tips; JSON/XLS, English (also ES/PT) | **ShelfLifeEngine reference data** (authoritative, not ML) | Official US government data, **CC0 (Public Domain / Creative Commons Zero)** — the only dataset in this plan with a fully unambiguous open licence | US-centric naming and a few US-specific items; extend with an alias table for Indian produce names (turmeric, curry leaves, etc. may be absent — add via a supplementary manually-curated table, cited as your own addition, not as USDA data) |
| D7 | **Field set** (self-collected) | Protocol below | v0 = 100 → v1 = 300 | **Evaluation truth + light fine-tuning/calibration** | Only source matching real kitchens/fridges | Small; must track ripening over days (see §4) |

## 2.1 Rejected/supplementary candidates

| Dataset | Why not primary |
|---|---|
| v1's own 10-seed-image synthetic set | The exact failure being fixed: 10 originals augmented to 1,000 then randomly split leaks near-duplicates between train/val/test |
| Generic ImageNet-pretrained labels (v1's MobileNetV3 item-ID) | 1000 generic classes, not food-specific, no freshness signal, and includes many irrelevant non-food classes |
| Random Roboflow "rotten food" projects with unclear provenance | Licence and label-quality unverified; use only after individual registry review |

## 3. How the datasets feed the pipeline

```mermaid
flowchart LR
  D3[Fruits-360] --> Pre[Pretrain item-ID head]
  D4[GroceryStoreDataset] --> Pre
  Pre --> PCls[Produce classifier - two heads]
  D1[Kalluri fresh/rotten] --> PCls
  D2[Sultana et al. fresh/rotten] --> PCls
  D7[Field set] --> PCls
  D5[Roboflow fridge sets] --> IDet[I-Det shelf detector]
  D7 --> IDet
  D6[USDA FoodKeeper] --> SL[ShelfLifeEngine - no ML]
  D7 -. evaluates .-> PCls
  D7 -. evaluates .-> IDet
```

## 4. Field test set protocol (mandatory) — ripening/spoiling time series
Unlike LaundryMann's field set (single snapshot per garment), FridgeASSIST's field set should capture **change over time**, because "spoiled" is a process, not a fixed appearance:
* Buy 10-15 produce items across your target classes (apple, banana, tomato, etc.).
* Photograph each item once daily for 5-10 days (same background, consistent light) until visibly spoiled or used.
* Label each day's photo `fresh` / `early-spoiling` / `spoiled` by your own judgement (and smell/texture where safe), not by the model.
* This directly supports threshold tuning for τ_high/τ_low (TDD §2) and produces the risk-coverage curve required in the Test Plan.
* Split 50% field-train (fine-tune/calibrate) / 50% field-test (final report only).
* Privacy: no people/faces in frame; strip EXIF.

## 5. Preparation steps per dataset
1. **D1:** use the published train/test split as-is (do not re-randomize); additionally run pHash dedup *within* each split to catch burst-photo duplicates; hold out 15% of the original train as validation, grouped by capture session if identifiable.
2. **D2:** map the paper's class list to your target produce set; verify licence on the Mendeley page before downloading; dedupe and group-split as above.
3. **D3:** subsample to your target produce classes (drop exotic classes not in scope); use only for pretraining the identification head, frozen before fine-tuning on D1/D2/D7.
4. **D4:** use fruit/vegetable subset only; no freshness label, so it contributes to the identification head and to background/domain diversity, not to the spoilage head.
5. **D5:** evaluate each candidate Roboflow project individually (image count, licence, box quality) before inclusion in the registry; expect to rely more on D7 for the detector than on D5.
6. **D6:** run `reference/import_foodkeeper.py`; verify ≥ 300 rows parsed; build `reference/aliases.yaml` for regional/alternate names; re-download and re-hash if `source_version`/`Data Last Modified` changes.

## 6. Expected data volumes and compute
D1 ≈ 13.6k images (small, fast); D2 size to confirm at download (budget for tens of thousands); D3 subsampled to a few thousand for pretraining only; total training compute similar order to LaundryMann's (a handful of ≤2-hour free-GPU-tier runs for the classifier; the detector may need more depending on D5 quality).

## 7. Legal/ethical tasks (Phase 0)
Fill the registry for D1-D7; read each licence page (D6 is confirmed CC0; the rest are "to verify"); cite Kalluri (2018) for D1, Sultana et al. for D2, Mureșan & Oltean (2018) for D3, Klasson et al. (2019) for D4, and USDA FSIS for D6 in the README; do not redistribute D1-D5 images in the repo — only manifests and download scripts.

## 8. Common data-engineering standard
## Common data-engineering standard (used by both projects)

### C1. Dataset registry (`datasets/REGISTRY.md`): required fields
`id`, `name`, `source URL`, `access method`, `version/date accessed`, `size (images, classes, annotations)`, `licence (verified text + date)`, `allowed use` (research / commercial / redistribution), `SHA-256 of archive`, `citation`, `known issues`, `used for (train/val/test/calibration/none)`.

### C2. Licence verification checklist (do this BEFORE training)
1. Open the source page and copy the licence text and date into the registry. 2. If the licence is missing or says "non-commercial/research only", mark all derived model weights **research-only** in the model card. 3. If images were scraped from a commercial site (e-commerce, search engines), do **not** redistribute the images; publish only manifests and download scripts. 4. Never commit dataset images to git. 5. Cite every dataset paper in the README.
*I could not verify licences for most sources below; treat every "licence" cell as "to verify".*

### C3. Split and leakage procedure
1. Load **original** (non-augmented) images only; discard vendor-provided augmented copies for evaluation (they contain near-duplicates of originals).
2. Compute perceptual hashes (pHash, 64-bit); cluster pairs with Hamming distance ≤ 6 into groups; also group by any available source key (product id, photographer, scene).
3. Split **by group**: 70% train / 15% val / 15% test (stratified by class where possible) with a fixed seed; write `manifest_{split}.csv` with path, label, group, SHA-256.
4. Freeze `test` manifest (commit hash). CI check: no `test` SHA-256 appears in any training manifest.
5. Augment **only** the training split, on the fly during training.

### C4. Field test set protocol (mandatory, self-collected)
* **Why:** public sets are studio/web-scraped; your users take phone photos in kitchens and bedrooms. This is the only honest estimate of real-world performance.
* **How:** two different phones; three lighting conditions (daylight window, warm bulb, dim); two backgrounds (bed/floor, cluttered table); 3 distances; vary rotation. Record metadata (phone, light, background, item/fabric, ground-truth label, date).
* **Labelling:** ground truth from garment tags/known items (not from a model). Have a second person re-label 10% to measure agreement.
* **Sizes:** v0 = 100 (Phase 0), v1 = 300 (Phase 4).
* **Use:** 50% *field-train* (for light fine-tuning and threshold/temperature calibration), 50% **field-test** (never touched until final reporting).
* **Privacy:** no faces, no identifiable backgrounds; strip EXIF.

### C5. Data versioning and provenance
Manifests and scripts in git; heavy data in DVC remote or plain object storage; each MLflow run logs dataset manifest hashes. A `datasets/README.md` shows the exact commands to rebuild every split from raw downloads.

### C6. Label quality assurance
Random 100-sample audit per dataset per class group; record label-error rate; if > 5% for a class, either relabel, drop the class, or down-weight (label smoothing).
