# 11. User Stories and Use Cases: FridgeASSIST 2.0

## Part A. Epics and user stories

### Epic E1 Accounts and households
**US-01 (FR-01)** As a new user I want to register and create a household so my family can share one inventory.
```gherkin
Given I register and create household "Sharma Home"
Then I am the owner
And I can invite members
```
**US-02 (FR-01)** As an owner I want to invite a member by email.
**US-03 (FR-12)** As a user I want to export or delete my data.
```gherkin
When I request deletion
Then my personal data is removed within 30 days
And shared household items remain with their creator anonymised if I leave
```

### Epic E2 Scan and identify
**US-04 (FR-02, FR-03)** As a user I want to photograph a shelf and get a proposed list of items.
```gherkin
Given a shelf photo with 4 visible items
When I scan it
Then I see up to 4 proposals, each with an item guess and confidence word
And nothing is added to inventory until I confirm
```
**US-05 (FR-04)** As a user I want to know if a fruit or vegetable looks spoiled.
```gherkin
Given a banana photo with visible dark patches
When analysis completes
Then the label is "looks_spoiled" with confidence "sure" or "likely"
And the word "safe" never appears anywhere in the response
```
**US-06 (FR-04)** As a user I want the app to say "Not sure" rather than guess wrong.
**US-07 (FR-03)** As a user scanning a packaged item, I want the app to tell me it can't judge freshness visually and ask for a date instead.

### Epic E3 Shelf life and inventory
**US-08 (FR-05)** As a user I want a suggested expiry date based on real storage guidance.
```gherkin
Given a tomato added today with location "fridge"
Then the suggested expiry uses the USDA FoodKeeper fridge window
And the conservative (minimum) end of the range is used by default
```
**US-09 (FR-06)** As a user I want to edit quantity, location, or dates.
**US-10 (FR-06)** As a user I want to mark an item consumed or discarded, and say why.
**US-11 (FR-06)** As two household members editing the same item at once, I want the second save to fail safely rather than silently overwrite.
```gherkin
Given Karan and Neha both open the same item
When Karan saves first, then Neha saves with the old version
Then Neha's save is rejected with a conflict, not silently overwritten
```

### Epic E4 Alerts
**US-12 (FR-07)** As a user I want a notification before food expires.
**US-13 (FR-07)** As a user I don't want duplicate alerts for the same item on the same day.
```gherkin
Given the alert scheduler runs twice in one day for the same expiring item
Then only one alert exists for that item, rule, and day
```
**US-14 (FR-07)** As a user I want alerts to respect my quiet hours.

### Epic E5 Devices
**US-15 (FR-08)** As an owner I want to enroll a fridge camera safely.
**US-16 (FR-08)** As the system I want to reject a captured image from a device with a bad or replayed signature.
```gherkin
Given a capture request with a timestamp from 20 minutes ago
Then it is rejected with 401 and no image is stored
```
**US-17 (FR-08)** As a user I want a spoiled-looking item from the fridge camera to prompt me to identify it, not silently create a mystery alert.

### Epic E6 Feedback and stats
**US-18 (FR-09)** As a user I want to correct a wrong item/state prediction.
**US-19 (FR-10)** As a user I want to see real waste stats, not placeholders.

## Part B. Use cases

### UC-01 Scan a shelf and add items
Actor: household member. Pre: logged in, household selected. Flow: capture/upload → sanitise → detect items → identify + assess each crop → shelf-life lookup per item → proposals shown → user edits/confirms → items created with events. Alt: low-confidence item → manual choice; packaged item → date prompt. Exception: no items detected → "No items found, try closer/brighter photo". Post: inventory updated; scan and proposals stored for audit.

### UC-02 Automatic device capture
Actor: enrolled device (machine). Pre: device active, secret provisioned. Flow: capture → sign request → gateway verifies → ingest → detect/assess → if any item looks spoiled, try to match to an existing inventory item by category+location+recency; if unmatched, create a **pending proposal** (not an alert) for a human to confirm. Exception: bad signature/replay/stale → 401, no processing, audit log entry.

### UC-03 Expiry and alert cycle
Actor: scheduler (system). Flow: every 15 min, per household, evaluate all active items against expiry and latest assessment → insert alerts respecting uniqueness → attempt delivery per user channel preference, honouring quiet hours → retry failed deliveries with back-off. Post: `alerts`/`alert_deliveries` updated; no duplicate alert for the same key.

### UC-04 Concurrent edit
Actor: two household members. Flow: both fetch item (version N) → member A saves (version N→N+1) → member B saves with stale `If-Match: N` → server returns 409 → client refetches and re-applies. Post: no lost update.

### UC-05 Manage privacy
Flow: Me → Export/Delete as in LaundryMann UC-05, adapted to households (leaving vs deleting).

### UC-06 Enroll a device
Actor: owner. Flow: request one-time code (10 min TTL) → enter code on device (or provisioning tool) → device exchanges code for `device_id` + secret → device begins sending signed heartbeats/captures → owner sees device "Online" in Me → Devices. Alt: code expired → regenerate.

## Part C. Story map (release view)

| Journey step | R1 | R2 | R3 | R4 |
|---|---|---|---|---|
| Sign up/household | US-01,02,03 | | | |
| Capture | | US-04 | | |
| Understand | | US-05,06,07 | | |
| Track | US-08,09,10,11 | | | |
| Notify | | US-12,13,14 | | |
| Automate | | | US-15,16,17 | |
| Improve | | US-18 | US-19 | |
