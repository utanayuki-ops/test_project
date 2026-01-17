# J-クレジット価格データ取得・蓄積

Jクレジットの価格を定期取得し、SQLiteで蓄積しつつExcelに出力するための簡易スクリプトです。

## 使い方

1. Python 3.10+ を用意
2. 依存関係をインストール

```bash
pip install -r requirements.txt
```

3. `config.json` を編集して、取得元URLや列名を指定
4. 実行

```bash
python main.py
```

## 設定例 (`config.json`) - PDF

```json
{
  "source_url": "https://www.jpx.co.jp/equities/carbon-credit/daily/files/jcrd20240110.pdf",
  "source_name": "J-Credit",
  "date_column": "trade_date",
  "price_column": "price",
  "date_format": "%Y/%m/%d",
  "currency": "JPY/t-CO2",
  "db_path": "data/jcredit_prices.db",
  "excel_path": "data/jcredit_prices.xlsx",
  "source_type": "pdf",
  "pdf_table_pages": "1",
  "pdf_date_header": "約定日",
  "pdf_price_header": "価格",
  "pdf_link_pattern": "daily/",
  "pdf_date_format_in_url": "%Y%m%d",
  "pdf_filename_suffix": "_cc_quotations.pdf",
  "pdf_time_zone": "Asia/Tokyo",
  "pdf_use_date_match": true
}
```

`source_url` はPDF/CSV/JSONのURLを指定します。PDFの場合は、PDF内の表ヘッダーに合わせて `pdf_date_header` と `pdf_price_header` を設定してください。
HTMLページを指定した場合は、`pdf_link_pattern` で一致するPDFリンクを抽出したうえで、当日の日付 (`pdf_date_format_in_url`) とファイル名の末尾 (`pdf_filename_suffix`) に一致するPDFを選択します。

### CSV/JSONの例

```json
{
  "source_url": "https://example.com/j-credit-prices.csv",
  "source_name": "J-Credit",
  "date_column": "date",
  "price_column": "price",
  "date_format": "%Y-%m-%d",
  "currency": "JPY/t-CO2",
  "db_path": "data/jcredit_prices.db",
  "excel_path": "data/jcredit_prices.xlsx",
  "source_type": "csv"
}
```

## 日次実行の例（cron）

```bash
0 8 * * * /usr/bin/python3 /path/to/main.py >> /path/to/logs/jcredit.log 2>&1
```

## 出力

- SQLite: `data/jcredit_prices.db`
- Excel: `data/jcredit_prices.xlsx`

価格推移の可視化や別システムへの連携は、SQLiteからの参照を推奨します。
