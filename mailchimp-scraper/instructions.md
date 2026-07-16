# Mailchimp Analytics Scraper — Claude Code Instructions

## Overview

Build a Python script `scrape.py` that fetches Mailchimp campaign analytics and stores
them in a local SQLite database `mailchimp.db`. The script uses the `mailchimp_marketing`
Python client (already used in the prototype) and is fully type-annotated and
pyright-clean.

## Reference Files

Two prototype files are provided:

- `hello.py` — working API calls for all five endpoints needed
- `types-example.py` — TypedDict definitions for API responses; use these as the basis
  for type annotations throughout

## Command-Line Interface

```
python scrape.py [OPTIONS]

Options:
  --since DATE        Only fetch campaigns sent on or after this date (ISO 8601,
                      e.g. 2024-06-01). Default: 180 days ago.
  --until DATE        Only fetch campaigns sent on or before this date (ISO 8601).
                      Default: today.
  --max-campaigns N   Stop after fetching N campaigns. Default: unlimited.
  --max-members N     Fetch at most N members per campaign per link (for click
                      details) and per campaign (for open details). Default: 1000.
  --db PATH           Path to SQLite database file. Default: mailchimp.db.
```

Use `argparse` for CLI parsing. All defaults should be defined as named constants
at the top of the file, including `DEFAULT_PAGE_SIZE = 1000` which is used as the
`count` parameter for all paginated API calls.

## Credentials and Configuration

Read from the same files as the prototype:

- `.credentials.json` — contains `mailchimp.api_key`
- `config.json` — contains `mailchimp.list_id` and `mailchimp.member_segment_id`

Use the same `TypedDict` types (`Creds`, `Config`, etc.) and `cast()` pattern from
the prototype.

## Database Schema

Create the database and all tables on first run if they do not exist
(`CREATE TABLE IF NOT EXISTS`). Use `sqlite3` from the standard library.

**All inserts use `INSERT OR REPLACE` throughout**, so consecutive runs are safe —
existing rows are updated in place rather than causing errors or duplicates.

All date/time values from the API are ISO 8601 strings. Parse them with
`datetime.fromisoformat()` before inserting and store as SQLite `DATETIME` columns.
This keeps them as text on disk (SQLite's native representation) while making intent
clear and enabling date comparisons in SQL queries.

### Table: `subscribers`

```sql
CREATE TABLE IF NOT EXISTS subscribers (
    email_id         TEXT PRIMARY KEY,
    email_address    TEXT NOT NULL,
    fname            TEXT,
    lname            TEXT,
    phone            TEXT,
    zip              TEXT,
    status           TEXT,
    timestamp_signup DATETIME,
    timestamp_opt    DATETIME,
    last_changed     DATETIME
);
```

Populated from `lists.get_segment_members_list`. Split `merge_fields` to extract
`FNAME`, `LNAME`, `PHONE`, `ZIP`.

### Table: `campaigns`

```sql
CREATE TABLE IF NOT EXISTS campaigns (
    campaign_id       TEXT PRIMARY KEY,
    send_time         DATETIME,
    emails_sent       INTEGER,
    subject_line      TEXT,
    title             TEXT,
    unique_opens      INTEGER,
    subscriber_clicks INTEGER
);
```

Populated from `campaigns.list`.

### Table: `links`

```sql
CREATE TABLE IF NOT EXISTS links (
    url_hash          TEXT PRIMARY KEY,
    url               TEXT NOT NULL,
    mailchimp_link_id TEXT
);
```

`url_hash` is `hashlib.md5(url.encode()).hexdigest()`. The same URL appearing in
multiple campaigns maps to one row. `mailchimp_link_id` stores the most recently
seen Mailchimp link ID for that URL (for inspection only; not a stable key).

### Table: `campaign_opens`

```sql
CREATE TABLE IF NOT EXISTS campaign_opens (
    campaign_id                TEXT NOT NULL,
    email_id                   TEXT NOT NULL,
    proxy_excluded_opens_count INTEGER,
    PRIMARY KEY (campaign_id, email_id)
);
```

Populated from `reports.get_campaign_open_details`.

### Table: `campaign_links`

```sql
CREATE TABLE IF NOT EXISTS campaign_links (
    campaign_id   TEXT NOT NULL,
    url_hash      TEXT NOT NULL,
    unique_clicks INTEGER,
    PRIMARY KEY (campaign_id, url_hash)
);
```

Populated from `reports.get_campaign_click_details`.

### Table: `clicks`

```sql
CREATE TABLE IF NOT EXISTS clicks (
    campaign_id TEXT NOT NULL,
    email_id    TEXT NOT NULL,
    url_hash    TEXT NOT NULL,
    clicks      INTEGER,
    PRIMARY KEY (campaign_id, email_id, url_hash)
);
```

Populated from `reports.get_subscribers_info` (one call per campaign per link).

## Fetch Order and Pagination

Fetch in this order:

All paginated calls use `DEFAULT_PAGE_SIZE` as the `count` parameter.

1. **Subscribers** — paginate `lists.get_segment_members_list` using `offset`/`count`
   until all members are retrieved. Respect `--max-members` as a hard cap on total
   subscribers fetched (for testing).

2. **Campaigns** — paginate `campaigns.list` with `status="sent"`,
   `sort_field="send_time"`, `sort_dir="DESC"`. Filter to the `--since`/`--until`
   date range after fetching. Stop pagination early once all campaigns in the current
   page predate `--since`. Respect `--max-campaigns`.

3. **For each campaign**, in order:
   a. **Open details** — paginate `reports.get_campaign_open_details`. Respect
      `--max-members`.
   b. **Click details** — paginate `reports.get_campaign_click_details`. For each
      URL returned, upsert into `links` and `campaign_links`.
   c. **Per-link subscriber clicks** — for each URL in the campaign, paginate
      `reports.get_subscribers_info`. Respect `--max-members`.

## Pagination Pattern

All paginated calls follow this pattern from the prototype:

```python
offset = 0
page_size = 1000
while True:
    response = client.some_api.some_method(
        ...,
        offset=offset,
        count=page_size,
        fields=[...],
    )
    if not isinstance(response, dict):
        raise TypeError("API call failed")
    items = response["<collection_key>"]
    if not items:
        break
    # process items, upsert to db
    offset += len(items)
    if offset >= response["total_items"]:
        break
```

## Error Handling

- Raise `TypeError` (with a descriptive message) when an API response is not a `dict`,
  following the pattern in the prototype.
- Let other exceptions propagate naturally; do not swallow errors.

## Progress Output

Print a one-line summary after each major step:

```
Fetched 1842 subscribers
Fetched 24 campaigns (2024-06-01 to 2025-01-15)
Campaign "Subject line here" (2024-12-01): 18 opens, 3 links, 47 click records
...
Done. Database written to mailchimp.db
```

## Type Annotations

- Annotate all functions with parameter and return types.
- Use the `TypedDict` definitions from `types-example.py` as the basis. Extend or
  add new `TypedDict`s as needed for any response shapes not already covered.
- The file must pass `pyright --strict` with no errors.
- Use `cast()` for API responses exactly as the prototype does.

## Dependencies

- `mailchimp_marketing` (already installed)
- Standard library only beyond that: `sqlite3`, `hashlib`, `argparse`, `json`,
  `pathlib`, `datetime`, `typing`

No additional `pip install` required.

## File Layout

Produce a single file: `scrape.py`. No modules, no packages.
