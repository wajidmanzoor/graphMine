#!/usr/bin/env python3
"""Builds a Tentō database of one of SemBench's ecomm samples (sf_N, made by SemBench's own
download.py from the Fashion Product Images dataset): Product (the attributes SemBench's queries and
ground truths use, the image file, the image vector), ProductText (title and description, their
vector) and Image (the image file, its vector), all vectors google/gemini-embedding-2 (768
dimensions, one space) with an HNSW index each, and a products.json of the same products for the
baselines and the scorers. ecomm_sf500.lbdb (W22, W23) was built this way on 2026-11-18.

Usage:
    OPENROUTER_API_KEY=... python3 scripts/paper/build_ecomm_lbdb.py \\
        ~/lbug_data/paper_eval/sembench_ecomm/data/sf_500 \\
        ~/lbug_data/paper_eval/sembench_ecomm/fashion-dataset \\
        ~/lbug_data/demo/ecomm_sf500.lbdb ~/lbug_data/ecomm_sf500/products.json
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LADYBUG = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(LADYBUG, "tools", "python_api", "build"))
import duckdb  # noqa: E402
import ladybug  # noqa: E402


def products_of(sample, source):
    """The products of the sample, with their fields from the dataset's style JSON."""
    ids = sorted(r[0] for r in duckdb.sql(
        f"SELECT id FROM read_parquet('{sample}/styles.parquet')").fetchall())
    out = []
    for i in ids:
        d = json.load(open(os.path.join(source, "styles", f"{i}.json")))["data"]
        typ = lambda k: ((d.get(k) or {}).get("typeName") or "")  # noqa: E731
        image = os.path.join(source, "images", f"{i}.jpg")
        assert os.path.exists(image), image
        out.append({
            "id": i, "title": d.get("productDisplayName") or "",
            "description": ((d.get("productDescriptors") or {}).get("description") or {})
            .get("value") or "",
            "price": d.get("price") or 0, "brand": d.get("brandName") or "",
            "base_colour": d.get("baseColour") or "", "colour1": d.get("colour1") or "",
            "colour2": d.get("colour2") or "", "master_category": typ("masterCategory"),
            "sub_category": typ("subCategory"), "article_type": typ("articleType"),
            "gender": d.get("gender") or "", "usage": d.get("usage") or "",
            "season": d.get("season") or "", "image": image})
    return out


def main():
    sample, source, db, products_json = (os.path.expanduser(a) for a in sys.argv[1:5])
    assert not os.path.exists(db), db
    products = products_of(sample, source)
    os.makedirs(os.path.dirname(products_json), exist_ok=True)
    json.dump(products, open(products_json, "w"), indent=1)
    conn = ladybug.Connection(ladybug.Database(db))
    q = lambda s, params=None: conn.execute(s, params or {}).get_all()  # noqa: E731
    for ext in ("llm", "vector"):
        q(f"LOAD EXTENSION '{LADYBUG}/extension/{ext}/build/lib{ext}.lbug_extension'")
    q("CREATE NODE TABLE Product(id INT64 PRIMARY KEY, title STRING, description STRING, "
      "price INT64, brand STRING, base_colour STRING, colour1 STRING, colour2 STRING, "
      "master_category STRING, sub_category STRING, article_type STRING, gender STRING, "
      "usage STRING, season STRING, image STRING, emb FLOAT[768])")
    q("CREATE NODE TABLE ProductText(id INT64 PRIMARY KEY, title STRING, description STRING, "
      "price INT64, emb FLOAT[768])")
    q("CREATE NODE TABLE Image(id INT64 PRIMARY KEY, file STRING, emb FLOAT[768])")
    fields = [k for k in products[0] if k != "id"]
    for p in products:
        q("CREATE (:Product {id: $id, " + ", ".join(f"{k}: ${k}" for k in fields) + "})", p)
        q("CREATE (:ProductText {id: $id, title: $t, description: $d, price: $p})",
          {"id": p["id"], "t": p["title"], "d": p["description"], "p": p["price"]})
        q("CREATE (:Image {id: $id, file: $f})", {"id": p["id"], "f": p["image"]})
    t0 = time.time()
    q("MATCH (i:Image) SET i.emb = CREATE_IMAGE_EMBEDDING(i.file, 'openrouter', "
      "'google/gemini-embedding-2', 768)")
    q("MATCH (i:Image), (p:Product) WHERE i.id = p.id SET p.emb = i.emb")
    t1 = time.time()
    q("MATCH (d:ProductText) SET d.emb = CREATE_EMBEDDING(substring(concat(d.title, ' ', "
      "d.description), 1, 6000), 'openrouter', 'google/gemini-embedding-2', 768)")
    print(f"embeddings: {len(products)} images {t1 - t0:.0f}s, descriptions "
          f"{time.time() - t1:.0f}s", flush=True)
    for table, index in (("ProductText", "desc_idx"), ("Image", "img_idx"),
                         ("Product", "prod_idx")):
        q(f"CALL CREATE_VECTOR_INDEX('{table}', '{index}', 'emb', metric := 'cosine')")
    print(q("MATCH (p:Product) RETURN count(*), count(p.emb)"),
          q("MATCH (d:ProductText) RETURN count(d.emb)"), q("MATCH (i:Image) RETURN count(i.emb)"))
    q("CHECKPOINT")
    del conn
    print("done:", db, os.path.getsize(db), "bytes")


if __name__ == "__main__":
    main()
