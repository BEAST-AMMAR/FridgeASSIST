# 10. UI/UX Design and Wireframes: FridgeASSIST 2.0

## 1. UX goals and why v1's UI is replaced
v1's `script.js` rebuilds lists with `innerHTML` from unsanitised item names (stored XSS risk) and shows "Rotten %" as if it were a lab measurement. v2 uses one React PWA, escapes all data by default, and always shows a **label + confidence word**, never a bare percentage as ground truth.

## 2. Information architecture

```mermaid
flowchart TD
  Root[App shell: bottom tab bar] --> Home[Home: Use soon]
  Root --> Scan[Scan]
  Root --> Inventory[Inventory]
  Root --> Alerts[Alerts]
  Root --> Me[Me / Household]
  Scan --> Prop[Review proposals]
  Prop --> Conf[Confirm -> Inventory]
  Inventory --> Item[Item detail]
  Item --> Hist[Assessment history]
  Me --> Members[Household members]
  Me --> Devices[Devices]
  Me --> Priv[Privacy: export / delete / training opt-in]
```

## 3. Task flows tested in usability sessions
T1 "Add 3 items from a shelf photo" (≤ 60 s). T2 "Find what to use today". T3 "Fix a wrong item name". T4 "Invite a housemate". T5 "Enroll the fridge camera".

## 4. Wireframes (mobile, 360×780)

### W1 Home ("Use soon")
```
+--------------------------------+
| FridgeASSIST      [household▾] |
| Use today (2)                  |
|  [thumb] Tomato   Looks fresh  |
|          Best by today          |
|  [thumb] Milk (opened) Use soon |
|--------------------------------|
| Expiring in 2 days (3)         |
|  ...                           |
|--------------------------------|
| ⚠ 1 item looks spoiled — check |
|--------------------------------|
| Home | Scan | Inventory | Alerts | Me |
+--------------------------------+
```

### W2 Scan
```
+--------------------------------+
| Scan                     (?)   |
|  [ live camera / shelf frame ] |
|  Tip: capture the whole shelf  |
|  Mode: (•) Shelf  ( ) Single   |
|  [ Upload photo ]   ( ◉ )      |
+--------------------------------+
```

### W3 Review proposals
```
+--------------------------------+
| ← 4 items found          (?)   |
| [thumb] Tomato   Likely  ▾     |
|         Looks fresh            |
|         Fridge · exp ~5 days   |
| [thumb] ?? Unknown item        |
|         [ Choose item ▾ ]      |
| [thumb] Banana   Sure          |
|         ⚠ Looks spoiled        |
| [thumb] Milk carton (package)  |
|         No visual check ·      |
|         [ Set opened date ]    |
|                                |
| [ Confirm and add 4 items ]    |
+--------------------------------+
```

### W4 Item detail
```
+--------------------------------+
| ← Tomato                  ⋮    |
| [photo]                        |
| Status: Looks fresh (likely)   |
| Fridge · Best by 24 Sep        |
| Source: USDA FoodKeeper (fridge)|
| [ Why this date? ▾ ]           |
|--------------------------------|
| History                        |
|  20 Sep  Added (scan)          |
|  22 Sep  Checked: looks fresh  |
|--------------------------------|
| [ Mark used ] [ Discarded ▾ ]  |
| [ Edit ] [ Fix a detail ]      |
+--------------------------------+
```

### W5 Not-applicable / unsure states
```
| Milk (carton)                  |
| We can't check freshness by    |
| photo for packaged items.      |
| We'll remind you from the      |
| printed or opened date.        |
| [ Set opened date ]            |
```
```
| Banana                         |
| Not sure from the photo.       |
| [ Looks fine ] [ Looks spoiled]|
```

### W6 Alerts
```
| Alerts                         |
| Today                          |
|  ⚠ Banana looks spoiled  [Ack] |
|  ⏰ Milk: use today       [Ack]|
| Earlier                        |
|  ...                           |
| Settings: quiet hours 22:00-07 |
```

### W7 Inventory (list/grid)
```
| Inventory        [ + Add ]     |
| Filter: All | Fridge | Freezer |
| [card] Tomato  Fridge  OK      |
| [card] Milk    Fridge  Soon    |
| [card] Banana  Counter Spoiled |
```

### W8 Household and devices
```
| Household: Sharma Home         |
| Members: Neha (owner), Karan   |
| [ Invite by email ]            |
|--------------------------------|
| Devices                        |
|  Fridge Cam #1   ● Online      |
|  [ Enroll new device ]         |
```

### W9 Me / Privacy
```
| Me                              |
| Notifications: Push ✓ Email ✓  |
| Quiet hours  [22:00 - 07:00]    |
| [ ] Allow my corrections to     |
|     improve models (off)        |
| [ Export my data ]              |
| [ Delete account ]              |
```

## 5. Interaction states matrix

| Screen | Empty | Loading | Error | Low-confidence |
|---|---|---|---|---|
| Home | "Nothing tracked yet — Scan your fridge" | Skeleton | Retry banner | n/a |
| Review proposals | n/a | Skeleton rows | "Couldn't analyse, try again" | W5 patterns |
| Inventory | First-use prompt | Skeleton cards | Retry | n/a |

## 6. Microcopy rules
* Confidence words only: "Sure / Likely / Guess / Not sure" — never a raw percentage in the main view (percentage only inside "Why this date?"/"Why this result?").
* Never say "safe to eat"; use "looks fresh/spoiled", "use soon", "check before using".
* Persistent small-print disclaimer on any freshness result: "Visual indicator only. Always check the item yourself."

## Design system foundations (shared)

### Principles
1. **Honest uncertainty**: always show confidence in words ("Likely cotton", "Not sure") plus an easy way to correct. Never show a bare percentage as truth.
2. **Safety first, then convenience**: warnings are visually distinct and never hidden behind a tap.
3. **One primary action per screen**: scan first, everything else second.
4. **Camera-first, thumb-friendly**: primary controls in the bottom 40% of the screen on mobile.
5. **Explain why**: every recommendation has a "Why?" that lists the evidence and rule used.

### Design tokens (CSS custom properties)

```css
:root {
  /* Color: light theme */
  --bg: #F7F8FA;         --surface: #FFFFFF;     --surface-2: #EEF1F5;
  --text: #14171C;       --text-muted: #5A6472;  --border: #D9DEE5;
  --primary: #2F6FED;    --primary-contrast: #FFFFFF;
  --success: #1E8E5A;    --warning: #B26B00;     --danger: #C62828;   --info: #0B6E99;
  --focus: #1B4FD1;
  /* Spacing (4px base) */
  --s-1: 4px; --s-2: 8px; --s-3: 12px; --s-4: 16px; --s-5: 24px; --s-6: 32px; --s-7: 48px;
  /* Radius / elevation */
  --r-sm: 6px; --r-md: 12px; --r-lg: 20px;
  --shadow-1: 0 1px 2px rgba(20,23,28,.08); --shadow-2: 0 6px 20px rgba(20,23,28,.12);
  /* Type */
  --font: "Inter", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  --fs-xs: 12px; --fs-sm: 14px; --fs-md: 16px; --fs-lg: 20px; --fs-xl: 28px;
  --lh: 1.5;
  /* Motion */
  --ease: cubic-bezier(.16,1,.3,1); --t-fast: 120ms; --t-med: 220ms;
}
@media (prefers-color-scheme: dark) {
  :root { --bg:#0E1116; --surface:#161B22; --surface-2:#1E252E; --text:#E8ECF1;
          --text-muted:#9AA6B5; --border:#2A323D; --primary:#6C9BFF; --focus:#8FB3FF; }
}
@media (prefers-reduced-motion: reduce) { * { animation: none !important; transition: none !important; } }
```

Why these choices: the old UI used a heavy "glassmorphism/obsidian" theme injected with aggressive CSS overrides on Streamlit; it was fragile and low-contrast. A restrained token system is easier to keep accessible (WCAG 2.2 AA contrast ≥ 4.5:1 for text) and to theme.

### Core components

| Component | Purpose | States to design |
|---|---|---|
| `CameraCapture` | Live camera + framing guide + shutter | permission-denied, low-light hint, blur warning |
| `ConfidenceChip` | Words + icon for High / Medium / Low / Unsure | all four |
| `EvidenceCard` | "Why?" panel listing detections and rules | collapsed / expanded |
| `WarningBanner` | Safety/care warnings | info / warning / danger |
| `CorrectionSheet` | Bottom sheet to fix a wrong label | idle / saving / saved |
| `ItemCard` | Thumbnail + name + status | default / selected / loading skeleton |
| `EmptyState` | Friendly first-use guidance | per screen |
| `Toast` | Non-blocking feedback (aria-live polite) | success / error |

### Accessibility checklist (WCAG 2.2 AA)
Keyboard operable; visible focus ring (`--focus`, 3 px); labels for all inputs; alt text for result images ("Photo of your shirt with 2 stain regions outlined"); do not rely on color alone (icons + text); touch targets ≥ 44×44 px; `aria-live` for analysis results; supports 200% zoom; respects reduced motion; camera alternative (file upload) always available.

### Content style
Plain language, no jargon in primary text ("Wash cold, gentle" not "BIN_D"), numbers with units (30 °C), and never claim certainty the model doesn't have.

## FridgeASSIST-specific visual language
* Status colours: `ok` = success, `expiring_soon` = warning, `expired`/`looks_spoiled` = danger, `not_applicable` = muted info.
* Every date shows its source as a small tag: "USDA" / "You set this" / "From label".
* Device status uses a coloured dot + last-seen time, never technical jargon (no MAC addresses in the main UI; details in an advanced panel).

## Figma/handoff notes
Frames at 360, 768, 1280 px; components: `StatusBadge`, `ConfidenceChip`, `ProposalRow`, `AlertRow`, `DeviceRow`, `SourceTag`; tokens exported to `tokens.json`.
