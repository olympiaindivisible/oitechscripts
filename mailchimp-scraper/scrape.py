import argparse
import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import TypedDict, cast

import mailchimp_marketing
from mailchimp_marketing.api_client import ApiClientError


DEFAULT_PAGE_SIZE = 1000
DEFAULT_SINCE_DAYS = 180
DEFAULT_MAX_MEMBERS = 1000000
DEFAULT_DB_PATH = "mailchimp.db"
CREDENTIALS_PATH = ".credentials.json"
CONFIG_PATH = "config.json"

SCHEMA_SQL = """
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

CREATE TABLE IF NOT EXISTS campaigns (
    campaign_id       TEXT PRIMARY KEY,
    send_time         DATETIME,
    emails_sent       INTEGER,
    subject_line      TEXT,
    title             TEXT,
    unique_opens      INTEGER,
    subscriber_clicks INTEGER
);

CREATE TABLE IF NOT EXISTS links (
    url_hash          TEXT PRIMARY KEY,
    url               TEXT NOT NULL,
    mailchimp_link_id TEXT
);

CREATE TABLE IF NOT EXISTS campaign_opens (
    campaign_id                TEXT NOT NULL,
    email_id                   TEXT NOT NULL,
    proxy_excluded_opens_count INTEGER,
    PRIMARY KEY (campaign_id, email_id)
);

CREATE TABLE IF NOT EXISTS campaign_links (
    campaign_id   TEXT NOT NULL,
    url_hash      TEXT NOT NULL,
    unique_clicks INTEGER,
    PRIMARY KEY (campaign_id, url_hash)
);

CREATE TABLE IF NOT EXISTS clicks (
    campaign_id TEXT NOT NULL,
    email_id    TEXT NOT NULL,
    url_hash    TEXT NOT NULL,
    clicks      INTEGER,
    PRIMARY KEY (campaign_id, email_id, url_hash)
);
"""


class MailchimpCreds(TypedDict):
    api_key: str


class Creds(TypedDict):
    mailchimp: MailchimpCreds


class MailchimpConfig(TypedDict):
    list_id: str
    member_segment_id: int


class Config(TypedDict):
    mailchimp: MailchimpConfig


class MemberStats(TypedDict):
    avg_open_rate: float
    avg_click_rate: float


class MergeFields(TypedDict, total=False):
    FNAME: str
    LNAME: str
    PHONE: str
    ZIP: str


class SegmentMembersItem(TypedDict):
    id: str
    email_address: str
    full_name: str
    status: str
    merge_fields: MergeFields
    stats: MemberStats
    timestamp_signup: str
    timestamp_opt: str
    member_rating: int
    last_changed: str


class GetSegmentMembersListResponse(TypedDict):
    members: list[SegmentMembersItem]
    total_items: int


class CampaignSettings(TypedDict):
    subject_line: str
    title: str


class CampaignReportSummary(TypedDict):
    unique_opens: int
    subscriber_clicks: int


class Campaign(TypedDict):
    id: str
    send_time: str
    emails_sent: int
    settings: CampaignSettings
    report_summary: CampaignReportSummary


class CampaignsListResponse(TypedDict):
    campaigns: list[Campaign]
    total_items: int


class OpenActivity(TypedDict):
    email_id: str
    proxy_excluded_opens_count: int


class OpenDetailReport(TypedDict):
    members: list[OpenActivity]
    total_items: int


class ClickDetailReportItem(TypedDict):
    id: str
    url: str
    unique_clicks: int


class ClickDetailReport(TypedDict):
    urls_clicked: list[ClickDetailReportItem]
    total_items: int


class SubscriberInfoMember(TypedDict):
    email_id: str
    clicks: int


class GetSubscribersInfoResponse(TypedDict):
    members: list[SubscriberInfoMember]
    total_items: int


@dataclass
class CliArgs:
    since: date
    until: date
    max_campaigns: int | None
    max_members: int
    db: str


def parse_args() -> CliArgs:
    parser = argparse.ArgumentParser(
        description="Fetch Mailchimp campaign analytics into a SQLite database."
    )
    _ = parser.add_argument(
        "--since",
        type=date.fromisoformat,
        default=datetime.now().astimezone().date() - timedelta(days=DEFAULT_SINCE_DAYS),
        help=(
            "Only fetch campaigns sent on or after this date (ISO 8601). "
            "Default: 180 days ago."
        ),
    )
    _ = parser.add_argument(
        "--until",
        type=date.fromisoformat,
        default=datetime.now().astimezone().date(),
        help=(
            "Only fetch campaigns sent on or before this date (ISO 8601). "
            "Default: today."
        ),
    )
    _ = parser.add_argument(
        "--max-campaigns",
        type=int,
        default=None,
        help="Stop after fetching N campaigns. Default: unlimited.",
    )
    _ = parser.add_argument(
        "--max-members",
        type=int,
        default=DEFAULT_MAX_MEMBERS,
        help=(
            "Fetch at most N members per campaign per link (for click details) "
            "and per campaign (for open details). Default: 1000000."
        ),
    )
    _ = parser.add_argument(
        "--db",
        type=str,
        default=DEFAULT_DB_PATH,
        help="Path to SQLite database file. Default: mailchimp.db.",
    )
    parsed = parser.parse_args()
    return CliArgs(
        since=cast(date, parsed.since),
        until=cast(date, parsed.until),
        max_campaigns=cast(int, parsed.max_campaigns),
        max_members=cast(int, parsed.max_members),
        db=cast(str, parsed.db),
    )


def load_creds() -> Creds:
    with Path(CREDENTIALS_PATH).open() as f:
        return cast(Creds, json.load(f))


def load_config() -> Config:
    with Path(CONFIG_PATH).open() as f:
        return cast(Config, json.load(f))


def build_client(creds: Creds) -> mailchimp_marketing.Client:
    api_key = creds["mailchimp"]["api_key"]
    return mailchimp_marketing.Client(
        {"api_key": api_key, "server": api_key.split("-")[-1]}
    )


def parse_iso_datetime(value: str) -> str | None:
    if not value:
        return None
    return datetime.fromisoformat(value).isoformat()


def fetch_subscribers(
    client: mailchimp_marketing.Client,
    list_id: str,
    segment_id: int,
    max_members: int,
    page_size: int,
) -> list[SegmentMembersItem]:
    members: list[SegmentMembersItem] = []
    offset = 0
    while True:
        count = min(page_size, max_members - len(members))
        if count <= 0:
            break
        response = client.lists.get_segment_members_list(
            list_id,
            str(segment_id),
            offset=offset,
            count=count,
            fields=[
                "members.id",
                "members.email_address",
                "members.full_name",
                "members.status",
                "members.merge_fields",
                "members.stats",
                "members.timestamp_signup",
                "members.timestamp_opt",
                "members.member_rating",
                "members.last_changed",
                "total_items",
            ],
        )
        if not isinstance(response, dict):
            msg = (
                "lists.get_segment_members_list call failed, "
                "probably a malformed request"
            )
            raise TypeError(msg)
        page = cast(GetSegmentMembersListResponse, cast(object, response))
        page_members = page["members"]
        if not page_members:
            break
        members.extend(page_members)
        offset += len(page_members)
        if offset >= page["total_items"] or len(members) >= max_members:
            break
    return members


def fetch_campaigns(
    client: mailchimp_marketing.Client,
    since: date,
    until: date,
    max_campaigns: int | None,
    page_size: int,
) -> list[Campaign]:
    campaigns: list[Campaign] = []
    offset = 0
    while True:
        response = client.campaigns.list(
            status="sent",
            offset=offset,
            count=page_size,
            sort_field="send_time",
            sort_dir="DESC",
            fields=[
                "campaigns.id",
                "campaigns.send_time",
                "campaigns.emails_sent",
                "campaigns.settings.subject_line",
                "campaigns.settings.title",
                "campaigns.report_summary.unique_opens",
                "campaigns.report_summary.subscriber_clicks",
                "total_items",
            ],
        )
        if not isinstance(response, dict):
            msg = "campaigns.list call failed, probably a malformed request"
            raise TypeError(msg)
        page = cast(CampaignsListResponse, cast(object, response))
        page_campaigns = page["campaigns"]
        if not page_campaigns:
            break

        # Results are sorted newest-first, so the first campaign older than
        # `since` means every campaign after it (this page and all later pages)
        # is too old, and we can stop paginating.
        exhausted = False
        for campaign in page_campaigns:
            send_date = datetime.fromisoformat(campaign["send_time"]).date()
            if send_date < since:
                exhausted = True
                break
            if send_date <= until:
                campaigns.append(campaign)
                if max_campaigns is not None and len(campaigns) >= max_campaigns:
                    exhausted = True
                    break
        if exhausted:
            break

        offset += len(page_campaigns)
        if offset >= page["total_items"]:
            break
    return campaigns


def fetch_campaign_opens(
    client: mailchimp_marketing.Client,
    campaign_id: str,
    max_members: int,
    page_size: int,
) -> list[OpenActivity]:
    opens: list[OpenActivity] = []
    offset = 0
    while True:
        count = min(page_size, max_members - len(opens))
        if count <= 0:
            break
        response = client.reports.get_campaign_open_details(
            campaign_id,
            offset=offset,
            count=count,
            fields=[
                "members.email_id",
                "members.proxy_excluded_opens_count",
                "total_items",
            ],
        )
        if not isinstance(response, dict):
            msg = (
                "reports.get_campaign_open_details call failed, "
                "probably a malformed request"
            )
            raise TypeError(msg)
        page = cast(OpenDetailReport, cast(object, response))
        page_opens = page["members"]
        if not page_opens:
            break
        opens.extend(page_opens)
        offset += len(page_opens)
        if offset >= page["total_items"] or len(opens) >= max_members:
            break
    return opens


def fetch_campaign_click_details(
    client: mailchimp_marketing.Client, campaign_id: str, page_size: int
) -> list[ClickDetailReportItem]:
    links: list[ClickDetailReportItem] = []
    offset = 0
    while True:
        response = client.reports.get_campaign_click_details(
            campaign_id,
            offset=offset,
            count=page_size,
            fields=[
                "urls_clicked.id",
                "urls_clicked.url",
                "urls_clicked.unique_clicks",
                "total_items",
            ],
        )
        if not isinstance(response, dict):
            msg = (
                "reports.get_campaign_click_details call failed, "
                "probably a malformed request"
            )
            raise TypeError(msg)
        page = cast(ClickDetailReport, cast(object, response))
        page_links = page["urls_clicked"]
        if not page_links:
            break
        links.extend(page_links)
        offset += len(page_links)
        if offset >= page["total_items"]:
            break
    return links


def fetch_link_subscribers(
    client: mailchimp_marketing.Client,
    campaign_id: str,
    link_id: str,
    max_members: int,
    page_size: int,
) -> list[SubscriberInfoMember]:
    subscribers: list[SubscriberInfoMember] = []
    offset = 0
    while True:
        count = min(page_size, max_members - len(subscribers))
        if count <= 0:
            break
        response = client.reports.get_subscribers_info(
            campaign_id,
            link_id,
            offset=offset,
            count=count,
            fields=["members.email_id", "members.clicks", "total_items"],
        )
        if not isinstance(response, dict):
            msg = (
                "reports.get_subscribers_info call failed, probably a malformed request"
            )
            raise TypeError(msg)
        page = cast(GetSubscribersInfoResponse, cast(object, response))
        page_subscribers = page["members"]
        if not page_subscribers:
            break
        subscribers.extend(page_subscribers)
        offset += len(page_subscribers)
        if offset >= page["total_items"] or len(subscribers) >= max_members:
            break
    return subscribers


def upsert_subscriber(conn: sqlite3.Connection, member: SegmentMembersItem) -> None:
    merge_fields = member["merge_fields"]
    _ = conn.execute(
        """
        INSERT OR REPLACE INTO subscribers
            (email_id, email_address, fname, lname, phone, zip, status,
             timestamp_signup, timestamp_opt, last_changed)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            member["id"],
            member["email_address"],
            merge_fields.get("FNAME"),
            merge_fields.get("LNAME"),
            merge_fields.get("PHONE"),
            merge_fields.get("ZIP"),
            member["status"],
            parse_iso_datetime(member["timestamp_signup"]),
            parse_iso_datetime(member["timestamp_opt"]),
            parse_iso_datetime(member["last_changed"]),
        ),
    )


def upsert_campaign(conn: sqlite3.Connection, campaign: Campaign) -> None:
    _ = conn.execute(
        """
        INSERT OR REPLACE INTO campaigns
            (campaign_id, send_time, emails_sent, subject_line, title,
             unique_opens, subscriber_clicks)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            campaign["id"],
            parse_iso_datetime(campaign["send_time"]),
            campaign["emails_sent"],
            campaign["settings"]["subject_line"],
            campaign["settings"]["title"],
            campaign["report_summary"]["unique_opens"],
            campaign["report_summary"]["subscriber_clicks"],
        ),
    )


def upsert_campaign_open(
    conn: sqlite3.Connection, campaign_id: str, open_activity: OpenActivity
) -> None:
    _ = conn.execute(
        """
        INSERT OR REPLACE INTO campaign_opens
            (campaign_id, email_id, proxy_excluded_opens_count)
        VALUES (?, ?, ?)
        """,
        (
            campaign_id,
            open_activity["email_id"],
            open_activity["proxy_excluded_opens_count"],
        ),
    )


def upsert_link(
    conn: sqlite3.Connection, url_hash: str, url: str, link_id: str
) -> None:
    _ = conn.execute(
        """
        INSERT OR REPLACE INTO links (url_hash, url, mailchimp_link_id)
        VALUES (?, ?, ?)
        """,
        (url_hash, url, link_id),
    )


def upsert_campaign_link(
    conn: sqlite3.Connection, campaign_id: str, url_hash: str, unique_clicks: int
) -> None:
    _ = conn.execute(
        """
        INSERT OR REPLACE INTO campaign_links (campaign_id, url_hash, unique_clicks)
        VALUES (?, ?, ?)
        """,
        (campaign_id, url_hash, unique_clicks),
    )


def upsert_click(
    conn: sqlite3.Connection,
    campaign_id: str,
    url_hash: str,
    subscriber: SubscriberInfoMember,
) -> None:
    _ = conn.execute(
        """
        INSERT OR REPLACE INTO clicks (campaign_id, email_id, url_hash, clicks)
        VALUES (?, ?, ?, ?)
        """,
        (campaign_id, subscriber["email_id"], url_hash, subscriber["clicks"]),
    )


def run(args: CliArgs) -> None:
    creds = load_creds()
    config = load_config()
    client = build_client(creds)

    conn = sqlite3.connect(args.db)
    _ = conn.executescript(SCHEMA_SQL)

    subscribers = fetch_subscribers(
        client,
        config["mailchimp"]["list_id"],
        config["mailchimp"]["member_segment_id"],
        args.max_members,
        DEFAULT_PAGE_SIZE,
    )
    for member in subscribers:
        upsert_subscriber(conn, member)
    conn.commit()
    print(f"Fetched {len(subscribers)} subscribers")

    campaigns = fetch_campaigns(
        client, args.since, args.until, args.max_campaigns, DEFAULT_PAGE_SIZE
    )
    for campaign in campaigns:
        upsert_campaign(conn, campaign)
    conn.commit()
    print(
        (
            f"Fetched {len(campaigns)} campaigns "
            f"({args.since.isoformat()} to {args.until.isoformat()})"
        )
    )

    for campaign in campaigns:
        campaign_id = campaign["id"]

        opens = fetch_campaign_opens(
            client, campaign_id, args.max_members, DEFAULT_PAGE_SIZE
        )
        for open_activity in opens:
            upsert_campaign_open(conn, campaign_id, open_activity)

        links = fetch_campaign_click_details(client, campaign_id, DEFAULT_PAGE_SIZE)
        link_url_hashes = {
            link["id"]: hashlib.md5(
                link["url"].encode(), usedforsecurity=False
            ).hexdigest()
            for link in links
        }
        for link in links:
            url_hash = link_url_hashes[link["id"]]
            upsert_link(conn, url_hash, link["url"], link["id"])
            upsert_campaign_link(conn, campaign_id, url_hash, link["unique_clicks"])

        click_record_count = 0
        for link in links:
            click_subscribers = fetch_link_subscribers(
                client, campaign_id, link["id"], args.max_members, DEFAULT_PAGE_SIZE
            )
            for subscriber in click_subscribers:
                upsert_click(conn, campaign_id, link_url_hashes[link["id"]], subscriber)
            click_record_count += len(click_subscribers)

        conn.commit()
        send_date = datetime.fromisoformat(campaign["send_time"]).date().isoformat()
        print(
            (
                f'Campaign "{campaign["settings"]["subject_line"]}" ({send_date}): '
                f"{len(opens)} opens, {len(links)} links, "
                f"{click_record_count} click records"
            )
        )

    conn.close()
    print(f"Done. Database written to {args.db}")


def main() -> None:
    try:
        run(parse_args())
    except ApiClientError as e:
        msg = f"API call failed: status={e.status_code} text={e.text}"
        raise Exception(msg) from e


if __name__ == "__main__":
    main()
