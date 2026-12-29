"""Pipeline tests against synthetic CSVs that mimic the upstream CSVOutputWriter.

Writer rules reproduced here (il_supermarket_parsers/utils/output_writers/csv_output_writer.py):
  * rows are flushed per source XML file;
  * within a file, a cell equal to the cell above it is written empty;
  * a genuinely empty value is written as the literal '' and is never masked.
"""
from __future__ import annotations

import csv
import zipfile
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from pipeline import config, etl, sanity

SENT = "''"
PRICE_HEADER = ["found_folder", "file_name", "chainid", "subchainid", "storeid", "bikoretno",
                "priceupdatedate", "itemcode", "itemtype", "itemname", "manufacturername",
                "manufacturecountry", "manufactureritemdescription", "unitqty", "quantity",
                "unitofmeasure", "bisweighted", "qtyinpackage", "itemprice", "unitofmeasureprice",
                "allowdiscount", "itemstatus"]
STORE_HEADER = ["found_folder", "file_name", "chainid", "chainname", "lastupdatedate", "lastupdatetime",
                "subchainid", "subchainname", "storeid", "bikoretno", "storetype", "storename",
                "address", "city", "zipcode"]

TODAY = datetime.now().strftime("%Y-%m-%d")
YESTERDAY = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")


@pytest.fixture(autouse=True)
def neutral_store_config(monkeypatch):
    """Tests use synthetic store ids; ignore the real pinned/override ids in config.py."""
    monkeypatch.setattr(config, "PINNED_STORE_IDS", {})
    monkeypatch.setattr(config, "EXTRA_BEER_SHEVA_STORE_IDS", {})


def ean13(body12: str) -> str:
    s = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(body12))
    return body12 + str((10 - s % 10) % 10)


MILK = ean13("729000000001")
BREAD = ean13("729000000002")
COLA = ean13("544900000099")
ONLY_RAMI = ean13("729000000777")


def write_flattened(path: Path, header: list[str], files: list[list[dict]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for rows in files:
            prev = None
            for r in rows:
                vals = [SENT if r.get(h) in (None, "") else str(r[h]) for h in header]
                out = vals if prev is None else [
                    "" if (v == p and v != SENT) else v for v, p in zip(vals, prev)]
                w.writerow(out)
                prev = vals


def price_file(chain_id: str, store: int, items: list[dict]) -> list[dict]:
    fname = f"PriceFull{chain_id}-{store:03d}-{TODAY.replace('-', '')}0300.gz"
    return [{"found_folder": "x", "file_name": fname, "chainid": chain_id, "subchainid": "1",
             "storeid": f"{store:03d}", "bikoretno": "7", "itemtype": "1", "unitqty": "ליטר",
             "quantity": "1", "unitofmeasure": "ליטר", "bisweighted": "0", "itemstatus": "1",
             "manufacturername": "יצרן", **it} for it in items]


def item(code, name, price, date=TODAY + " 08:00:00", **kw):
    return {"itemcode": code, "itemname": name, "itemprice": price, "priceupdatedate": date, **kw}


@pytest.fixture
def dataset(tmp_path: Path) -> Path:
    """Three chains, two Beer Sheva stores each + one Tel Aviv store."""
    chains = {
        "shufersal": ("7290027600007", "באר שבע"),
        "ramilevy": ("7290058140886", "9000"),        # city as CBS code
        "yohananof": ("7290803800003", "באר-שבע"),    # dash variant
    }
    for folder, (cid, bs_city) in chains.items():
        (tmp_path / folder).mkdir()
        stores = [{"chainid": cid, "storeid": s, "storename": f"סניף {s}", "address": f"רחוב {s}",
                   "city": c} for s, c in ((1, bs_city), (2, bs_city), (3, "תל אביב"))]
        chain_file = {"shufersal": "shufersal", "ramilevy": "rami_levy", "yohananof": "yohananof"}[folder]
        write_flattened(tmp_path / folder / f"store_file_{chain_file}.csv", STORE_HEADER, [stores])

        common = [item(MILK, "חלב 3%", "6.90"), item(BREAD, "לחם אחיד", "7.50"), item(COLA, "קולה", "9.90")]
        store1 = common + [
            item("123", "פנימי", "5.00", itemtype="0"),                       # D3: internal code
            item("2000000000008", "משקל", "12.00"),                           # prefix 2 → rejected
            item(MILK, "חלב 3%", "6.50", date=YESTERDAY + " 08:00:00"),       # older dup → loses
        ]
        if folder == "ramilevy":
            store1.append(item(ONLY_RAMI, "רק ברמי", "3.00"))
        files = [price_file(cid, 1, store1), price_file(cid, 2, common[:2]),
                 price_file(cid, 3, common * 1)]  # Tel Aviv — must be filtered out
        write_flattened(tmp_path / folder / f"price_full_file_{chain_file}.csv", PRICE_HEADER, files)
    return tmp_path


# ---------------------------------------------------------------------------
def test_forward_fill_restores_masked_cells_and_sentinel(tmp_path):
    p = tmp_path / "f.csv"
    write_flattened(p, ["a", "b", "c"], [[{"a": "1", "b": "x", "c": ""}, {"a": "1", "b": "x", "c": ""},
                                          {"a": "2", "b": "x", "c": "z"}]])
    raw = p.read_text(encoding="utf-8").splitlines()
    assert raw[2] == ",,''"  # masked a/b, sentinel c kept
    with etl.open_csv_text(p) as fh:
        _, rows = etl.iter_filled_rows(fh)
        assert list(rows) == [["1", "x", None], ["1", "x", None], ["2", "x", "z"]]


def test_zip_wrapped_csv(tmp_path):
    p = tmp_path / "f.csv"
    write_flattened(p, ["a"], [[{"a": "1"}, {"a": "2"}]])
    z = tmp_path / "f.csv.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.write(p, "f.csv")
    with etl.open_csv_text(z) as fh:
        _, rows = etl.iter_filled_rows(fh)
        assert [r[0] for r in rows] == ["1", "2"]


@pytest.mark.parametrize("raw,expected", [
    (MILK, MILK),
    ("0" + MILK, MILK),                      # GTIN-14 style padding
    ("96385074", "0000096385074"),           # EAN-8, zero-padded
    ("036000291452", "0036000291452"),       # UPC-A
    (MILK[:-1] + str((int(MILK[-1]) + 1) % 10), None),  # bad check digit
    ("2000000000008", None),                 # in-store prefix
    ("123", None), ("abc", None), ("", None), (None, None),
])
def test_normalize_barcode(raw, expected):
    assert etl.normalize_barcode(raw) == expected


@pytest.mark.parametrize("raw", ["2026-11-10 08:12:00", "2026-11-10T08:12:00", "2026/11/10 08:12",
                                 "2026-11-10", "10/11/2026 08:12"])
def test_parse_date_formats(raw):
    d = etl.parse_date(raw)
    assert d is not None and (d.year, d.month, d.day) == (2026, 11, 10) and d.tzinfo is not None


def test_parse_price():
    assert etl.parse_price("6.9") == Decimal("6.90")
    assert etl.parse_price("0") is None and etl.parse_price("-1") is None and etl.parse_price("x") is None


def test_beer_sheva_matching():
    assert etl.is_beer_sheva("באר שבע") and etl.is_beer_sheva("באר-שבע") and etl.is_beer_sheva("9000")
    assert etl.is_beer_sheva("Be'er Sheva") and not etl.is_beer_sheva("תל אביב")


def test_extract_end_to_end(dataset, monkeypatch):
    monkeypatch.setattr(config, "BRANCHES_PER_CHAIN", 2)
    args = type("A", (), {"local_dir": dataset, "data_dir": dataset, "reuse_downloads": False})()
    ex = etl.extract(args)

    # Tel Aviv store excluded; both Beer Sheva stores selected per chain.
    assert ex["selected"] == {"shufersal": [1, 2], "rami_levy": [1, 2], "yohananof": [1, 2]}
    rows = list(etl.iter_price_rows(ex["price_data"]))
    keys = [(r[0], r[1]) for r in rows]
    assert len(keys) == len(set(keys)), "D1 violated"

    by_key = {(r[0], r[1]): r for r in rows}
    # newest record wins (6.90 today beats 6.50 yesterday)
    assert by_key[(MILK, "shufersal-1")][5] == Decimal("6.90")
    # internal code and prefix-2 barcode never loaded (D3)
    assert all(r[0] not in ("0000000000123", "2000000000008") for r in rows)
    # every row has a branch (D2) and a date (B4)
    assert all(r[1] and r[10] for r in rows)

    s = ex["chain_stats"]["shufersal"]
    assert s["itemtype_counts"] == {"1": 7, "0": 1} and s["superseded"] == 1 and s["orphan_rows"] == 0
    assert ex["report"]["overlap"]["common_to_all"] == 3
    assert ex["report"]["overlap"]["per_chain"]["rami_levy"]["items"] == 4

    # Tiny fixture: 1 deliberately bad barcode in ~7 rows is >5%, so the gate trips…
    result = sanity.run_checks(ex["chain_stats"], ex["selected"], len(rows))
    assert {c.name for c in result.checks if not c.passed} == {
        "invalid_rows[shufersal]", "invalid_rows[rami_levy]", "invalid_rows[yohananof]"}
    # …and passes once the threshold is scaled to the fixture size.
    monkeypatch.setattr(config, "MAX_INVALID_RATE", 0.2)
    result = sanity.run_checks(ex["chain_stats"], ex["selected"], len(rows))
    assert result.passed, result.summary()


def _args(dataset):
    return type("A", (), {"local_dir": dataset, "data_dir": dataset, "reuse_downloads": False})()


def _pin_test_stores(monkeypatch):
    monkeypatch.setattr(config, "PINNED_STORE_IDS",
                        {"shufersal": [1, 2], "rami_levy": [1, 2], "yohananof": [1, 2]})
    monkeypatch.setattr(config, "KNOWN_STORES",
                        {"rami_levy": {1: ("שמור 1", "כתובת 1", "9000"), 2: ("שמור 2", "כתובת 2", "9000")}})


def test_missing_store_file_uses_saved_details(dataset, monkeypatch):
    """Kaggle published 2026-12-28 without Rami Levy's store file."""
    _pin_test_stores(monkeypatch)
    (dataset / "ramilevy" / "store_file_rami_levy.csv").unlink()
    ex = etl.extract(_args(dataset))
    assert ex["selected"] == {"shufersal": [1, 2], "rami_levy": [1, 2], "yohananof": [1, 2]}
    names = {r[0]: r[4] for r in ex["branch_rows"]}
    assert names["rami_levy-1"] == "שמור 1"
    assert names["shufersal-1"] == "סניף 1"  # other chains still use their own file


def test_missing_price_file_still_fails(dataset, monkeypatch):
    _pin_test_stores(monkeypatch)
    (dataset / "ramilevy" / "price_full_file_rami_levy.csv").unlink()
    with pytest.raises(FileNotFoundError):
        etl.extract(_args(dataset))


def test_kaggle_404_on_store_file_only(monkeypatch, tmp_path):
    def fake(file_path, data_dir, reuse=False):
        if "store_file" in file_path:
            raise etl.MissingSourceFile(file_path)
        return tmp_path / file_path
    monkeypatch.setattr(etl, "download_kaggle_file", fake)
    args = type("A", (), {"local_dir": None, "data_dir": tmp_path, "reuse_downloads": False})()
    price, store = etl.acquire(config.CHAINS[1], args)
    assert price.name == "price_full_file_rami_levy.csv" and store is None


def test_store_file_wins_over_saved_details(monkeypatch):
    _pin_test_stores(monkeypatch)
    stores = {1: etl.Store(1, "מהקובץ", "x", "9000")}
    assert etl.add_known_stores("rami_levy", stores) == [2]
    assert stores[1].name == "מהקובץ" and stores[2].name == "שמור 2"


# Captured at import: a fixture may clear the real pins during tests.
REAL_PINS, REAL_KNOWN = dict(config.PINNED_STORE_IDS), dict(config.KNOWN_STORES)


def test_every_pinned_store_has_saved_details():
    for chain, ids in REAL_PINS.items():
        assert set(ids) == set(REAL_KNOWN[chain])


def test_missing_column_is_schema_error(dataset):
    p = dataset / "shufersal" / "price_full_file_shufersal.csv"
    text = p.read_text(encoding="utf-8").replace("itemtype", "item_kind", 1)
    p.write_text(text, encoding="utf-8")
    with pytest.raises(etl.SchemaError, match="itemtype"):
        etl.scan_prices(p, {1})


def test_orphan_rows_fallback_to_filename(tmp_path):
    p = tmp_path / "p.csv"
    rows = price_file("7290027600007", 5, [item(MILK, "חלב", "6.90")])
    rows[0]["storeid"] = ""
    write_flattened(p, PRICE_HEADER, [rows])
    by_store, stats = etl.scan_prices(p, {5})
    assert stats.filename_fallback == 1 and MILK in by_store[5]


# ---------------------------------------------------------------------------
def _stats(**kw):
    base = dict(total_rows=1000, orphan_rows=0, manufacturer_rows=1000, invalid_barcode=0,
                invalid_price=0, invalid_date=0, missing_name=0)
    return {**base, **kw}


def test_sanity_blocks_high_orphan_rate():
    r = sanity.run_checks({"a": _stats(orphan_rows=60)}, {"a": [1]}, 100)
    assert not r.passed and any(c.name == "orphan_rows" and not c.passed for c in r.checks)


def test_sanity_blocks_high_invalid_rate():
    r = sanity.run_checks({"a": _stats(invalid_price=51)}, {"a": [1]}, 100)
    assert not r.passed


def test_sanity_branch_count_and_row_collapse():
    prev = {"rows_loaded": 1000, "branch_count": 9}
    r = sanity.run_checks({"a": _stats()}, {"a": [1, 2]}, 400, previous=prev)
    failed = {c.name for c in r.checks if not c.passed}
    assert failed == {"branch_count_stable", "rows_not_collapsed"}


def test_sanity_empty_chain_and_db_size():
    r = sanity.run_checks({"a": _stats()}, {"a": []}, 0, db_bytes=2 * 1024**3)
    failed = {c.name for c in r.checks if not c.passed}
    assert failed == {"branches[a]", "rows_loaded", "db_size"}


def test_sanity_stale_source_is_warning_only():
    old = datetime.now(timezone.utc) - timedelta(days=10)
    r = sanity.run_checks({"a": _stats()}, {"a": [1]}, 100, source_updated_at=old)
    assert r.passed and r.warnings


def test_shufersal_column_variants(tmp_path):
    """Real Shufersal header: priceupdatetime / manufacturename / lastsaledatetime."""
    header = [{"priceupdatedate": "priceupdatetime", "manufacturername": "manufacturename"}.get(h, h)
              for h in PRICE_HEADER] + ["lastsaledatetime"]
    rows = price_file("7290027600007", 1, [item(MILK, "חלב", "6.90", date="2024-06-12T00:57:00")])
    for r in rows:
        r["priceupdatetime"] = r.pop("priceupdatedate")
        r["manufacturename"] = r.pop("manufacturername")
        r["lastsaledatetime"] = "2026-11-09T21:26:35"
    p = tmp_path / "p.csv"
    write_flattened(p, header, [rows])
    by_store, _ = etl.scan_prices(p, {1})
    rec = by_store[1][MILK]
    assert rec.updated.year == 2024 and rec.manufacturer == "יצרן" and rec.last_sale.day == 9


def test_store_city_fallback_to_name(monkeypatch):
    S = etl.Store
    assert etl.store_in_beer_sheva("yohananof", S(40, "באר שבע", "unknown", "0"))
    assert not etl.store_in_beer_sheva("yohananof", S(42, "קניון הבאר", "unknown", "0"))
    # a real city that isn't Beer Sheva is never overridden by the name
    assert not etl.store_in_beer_sheva("shufersal", S(1, "באר שבע דרך", "x", "תל אביב"))
    monkeypatch.setitem(config.EXTRA_BEER_SHEVA_STORE_IDS, "yohananof", [42])
    assert etl.store_in_beer_sheva("yohananof", S(42, "קניון הבאר", "unknown", "0"))


def test_coalesces_both_spellings_in_one_file(tmp_path):
    """Real Rami Levy CSV: priceupdatetime AND priceupdatedate columns, one empty per row."""
    header = PRICE_HEADER + ["priceupdatetime", "itemnm"]
    a = price_file("7290058140886", 27, [item(MILK, "חלב", "6.90", date="")])
    a[0].update(priceupdatetime="2025-01-02T10:00:00")                    # date in the variant
    b = price_file("7290058140886", 27, [item(BREAD, "", "7.50")])
    b[0].update(itemnm="לחם")                                              # name in the variant
    p = tmp_path / "p.csv"
    write_flattened(p, header, [a, b])
    by_store, stats = etl.scan_prices(p, {27})
    assert stats.invalid_date == 0 and stats.missing_name == 0
    assert by_store[27][MILK].updated.year == 2025 and by_store[27][BREAD].name == "לחם"
