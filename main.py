import json
import os
import re
import sqlite3
import urllib.parse
from zoneinfo import ZoneInfo
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO, StringIO
from typing import Any

import pandas as pd
import pdfplumber
import requests


@dataclass(frozen=True)
class Config:
    source_url: str
    source_name: str
    date_column: str
    price_column: str
    date_format: str
    currency: str
    db_path: str
    excel_path: str
    source_type: str
    pdf_table_pages: str
    pdf_date_header: str
    pdf_price_header: str
    pdf_link_pattern: str
    pdf_date_format_in_url: str
    pdf_filename_suffix: str
    pdf_time_zone: str
    pdf_use_date_match: bool


def load_config(path: str) -> Config:
    with open(path, "r", encoding="utf-8") as file:
        raw = json.load(file)
    return Config(
        source_url=raw["source_url"],
        source_name=raw.get("source_name", "J-Credit"),
        date_column=raw["date_column"],
        price_column=raw["price_column"],
        date_format=raw.get("date_format", "%Y-%m-%d"),
        currency=raw.get("currency", "JPY/t-CO2"),
        db_path=raw.get("db_path", "data/jcredit_prices.db"),
        excel_path=raw.get("excel_path", "data/jcredit_prices.xlsx"),
        source_type=raw.get("source_type", "auto"),
        pdf_table_pages=str(raw.get("pdf_table_pages", "1")),
        pdf_date_header=raw.get("pdf_date_header", "Date"),
        pdf_price_header=raw.get("pdf_price_header", "Price"),
        pdf_link_pattern=raw.get("pdf_link_pattern", ""),
        pdf_date_format_in_url=raw.get("pdf_date_format_in_url", "%Y%m%d"),
        pdf_filename_suffix=raw.get("pdf_filename_suffix", "_cc_quotations.pdf"),
        pdf_time_zone=raw.get("pdf_time_zone", "Asia/Tokyo"),
        pdf_use_date_match=bool(raw.get("pdf_use_date_match", True)),
    )


def fetch_source_dataframe(config: Config) -> pd.DataFrame:
    if config.source_type == "pdf" or config.source_url.endswith(".pdf"):
        pdf_url = resolve_pdf_url(config)
        content = fetch_source_bytes(pdf_url)
        return parse_pdf_to_dataframe(content, config)

    if config.source_type in {"csv", "json", "auto"}:
        response = requests.get(config.source_url, timeout=30)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "")

        if (
            config.source_type == "csv"
            or config.source_url.endswith(".csv")
            or "text/csv" in content_type
        ):
            return pd.read_csv(StringIO(response.text))

        if (
            config.source_type == "json"
            or config.source_url.endswith(".json")
            or "application/json" in content_type
        ):
            payload: Any = response.json()
            return pd.DataFrame(payload)

    raise ValueError("Unsupported content type. Use CSV, JSON, or PDF.")


def fetch_source_bytes(source_url: str) -> bytes:
    if source_url.startswith(("http://", "https://")):
        response = requests.get(source_url, timeout=60)
        response.raise_for_status()
        return response.content

    with open(source_url, "rb") as file:
        return file.read()


def resolve_pdf_url(config: Config) -> str:
    if config.source_url.endswith(".pdf"):
        return config.source_url

    response = requests.get(config.source_url, timeout=30)
    response.raise_for_status()
    links = re.findall(r'href=[\"\\\']([^\"\\\']+\\.pdf)[\"\\\']', response.text)
    if not links:
        raise ValueError("No PDF links found on source page.")

    candidates = links
    if config.pdf_link_pattern:
        pattern = re.compile(config.pdf_link_pattern)
        candidates = [link for link in links if pattern.search(link)]

    if not candidates:
        raise ValueError("No PDF links matched pdf_link_pattern.")

    if config.pdf_use_date_match:
        tz = ZoneInfo(config.pdf_time_zone)
        date_key = datetime.now(tz=tz).strftime(config.pdf_date_format_in_url)
        suffix = config.pdf_filename_suffix
        dated_candidates = [
            link for link in candidates if f"{date_key}{suffix}" in link
        ]
        if not dated_candidates:
            raise ValueError(
                "No PDF links matched today's date. Check date format or filename suffix."
            )
        selected = dated_candidates[-1]
    else:
        selected = candidates[-1]

    return urllib.parse.urljoin(config.source_url, selected)


def parse_pdf_to_dataframe(content: bytes, config: Config) -> pd.DataFrame:
    pages = parse_pdf_pages(config.pdf_table_pages)
    date_header_key = normalize_header(config.pdf_date_header)
    price_header_key = normalize_header(config.pdf_price_header)
    records: list[dict[str, Any]] = []

    with pdfplumber.open(BytesIO(content)) as pdf:
        target_pages = pages or list(range(1, len(pdf.pages) + 1))
        for page_number in target_pages:
            page = pdf.pages[page_number - 1]
            tables = page.extract_tables()
            for table in tables:
                if not table or not table[0]:
                    continue
                headers = table[0]
                normalized_headers = [normalize_header(header) for header in headers]
                if date_header_key not in normalized_headers or price_header_key not in normalized_headers:
                    continue
                date_index = normalized_headers.index(date_header_key)
                price_index = normalized_headers.index(price_header_key)
                for row in table[1:]:
                    if not row or len(row) <= max(date_index, price_index):
                        continue
                    records.append(
                        {
                            config.date_column: row[date_index],
                            config.price_column: row[price_index],
                        }
                    )

    if not records:
        raise ValueError("No matching tables found in PDF. Check header settings.")

    return pd.DataFrame(records)


def parse_pdf_pages(raw_pages: str) -> list[int]:
    if raw_pages.lower() == "all":
        return []
    pages: list[int] = []
    for part in raw_pages.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start, end = part.split("-", maxsplit=1)
            pages.extend(range(int(start), int(end) + 1))
        else:
            pages.append(int(part))
    return pages


def normalize_header(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip().lower()


def normalize_prices(df: pd.DataFrame, config: Config) -> pd.DataFrame:
    required = {config.date_column, config.price_column}
    missing = required - set(df.columns)
    if missing:
        raise KeyError(f"Missing columns in source: {', '.join(sorted(missing))}")

    normalized = df[[config.date_column, config.price_column]].copy()
    normalized.replace(r"^\\s*$", pd.NA, regex=True, inplace=True)
    normalized.rename(
        columns={
            config.date_column: "price_date",
            config.price_column: "price",
        },
        inplace=True,
    )
    normalized["price_date"] = pd.to_datetime(
        normalized["price_date"], format=config.date_format, errors="raise"
    ).dt.date
    normalized["price"] = pd.to_numeric(
        normalized["price"].astype(str).str.replace(",", ""),
        errors="raise",
    )
    normalized["currency"] = config.currency
    normalized["source"] = config.source_name
    normalized["created_at"] = datetime.utcnow().isoformat(timespec="seconds")
    return normalized


def ensure_database(path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS prices (
            price_date TEXT NOT NULL,
            price REAL NOT NULL,
            currency TEXT NOT NULL,
            source TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_prices_unique
        ON prices(price_date, currency, source)
        """
    )
    connection.commit()
    return connection


def upsert_prices(connection: sqlite3.Connection, df: pd.DataFrame) -> int:
    rows = df.to_dict(orient="records")
    connection.executemany(
        """
        INSERT OR IGNORE INTO prices
            (price_date, price, currency, source, created_at)
        VALUES
            (:price_date, :price, :currency, :source, :created_at)
        """,
        rows,
    )
    connection.commit()
    return connection.total_changes


def export_to_excel(connection: sqlite3.Connection, output_path: str) -> None:
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    df = pd.read_sql_query(
        """
        SELECT price_date, price, currency, source, created_at
        FROM prices
        ORDER BY price_date ASC
        """,
        connection,
    )
    df.to_excel(output_path, index=False)


def main() -> None:
    config = load_config("config.json")
    raw_df = fetch_source_dataframe(config)
    normalized = normalize_prices(raw_df, config)

    connection = ensure_database(config.db_path)
    try:
        inserted = upsert_prices(connection, normalized)
        export_to_excel(connection, config.excel_path)
    finally:
        connection.close()

    print(f"Inserted {inserted} new rows.")


if __name__ == "__main__":
    main()
