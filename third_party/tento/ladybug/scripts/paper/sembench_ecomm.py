#!/usr/bin/env python3
"""SemBench E-Commerce (SemBench, PVLDB 19(8), 2026; github.com/SemBench/SemBench, scenario `ecomm`;
user, 2026-11-18: at scale factor 500, SemBench's own, after sf2000 was set aside the same evening):
data, ground truth and quality for the paper's runs.

The data are SemBench's own sample sf_500 of the Fashion Product Images dataset, made by its
download.py (DuckDB reservoir sample of 457 products with seed 12345600, plus the 43 products its
queries need), in ~/lbug_data/paper_eval/sembench_ecomm/data/sf_500; the images are the dataset's.
The same sample serves W22 and W23. Tento reads ecomm_sf500.lbdb (build_ecomm_lbdb.py), the baselines products.json beside it or the
parquet files. SEi is SemBench's query Qi.

The ground truth is SemBench's (ecomm_scenario.get_ground_truth): the ground_truth SQL of each
query's TOML file, run in DuckDB on the sample's parquet files. The quality follows SemBench's
evaluator (evaluator/generic_evaluator.py): F1 over the result ids (pairs and outfits as ids joined
by "-"; SE12 over (id, brand, category), lower case), the adjusted Rand index over the ids both
sides label (SE3 to SE6).

Usage:
    python3 sembench_ecomm.py truth      # prints the size of each ground truth
"""
import os
import sys

E = os.path.expanduser("~/lbug_data/paper_eval")
SF = 500
DATA = os.path.join(E, "sembench_ecomm", "data", f"sf_{SF}")
PRODUCTS = os.path.expanduser(f"~/lbug_data/ecomm_sf{SF}/products.json")
TENTO_DB = os.path.expanduser(f"~/lbug_data/demo/ecomm_sf{SF}.lbdb")

# SemBench's ground_truth SQL (files/ecomm/queries/q*.toml), unchanged.
GOLD = {
    "SE1": """
select id
from read_parquet('styles_details.parquet')
where true
  and articleType.typeName = 'Backpacks'
  and brandName = 'Reebok';
""",
    "SE2": """
select id
from read_parquet('styles_details.parquet')
where true
  and articleType.typeName = 'Sports Shoes'
  and list_has_all([baseColour, colour1, colour2], ['Yellow', 'Silver']);
""",
    "SE3": """
SELECT id, brandName AS category
FROM read_parquet('styles_details.parquet')
""",
    "SE4": """
SELECT id, baseColour as category
FROM read_parquet('styles_details.parquet')
WHERE baseColour IN ('Black', 'Blue', 'Red', 'White', 'Orange', 'Green');
""",
    "SE5": """
SELECT id, subCategory.typeName AS category
FROM read_parquet('styles_details.parquet')
WHERE true
  AND masterCategory.typeName = 'Apparel'
  AND subCategory.typeName NOT IN ('Saree', 'Apparel Set', 'Loungewear and Nightwear')
""",
    "SE6": """
SELECT id, subCategory.typeName AS category
FROM read_parquet('styles_details.parquet')
WHERE true
  AND masterCategory.typeName = 'Apparel'
  AND subCategory.typeName NOT IN ('Saree', 'Apparel Set', 'Loungewear and Nightwear')
""",
    "SE7": """
WITH product_selection AS (
  SELECT *
  FROM read_parquet('styles_details.parquet')
  WHERE true
    AND price <= 500
)
SELECT p1.id || '-' || p2.id AS id
FROM product_selection p1
JOIN product_selection p2
  ON p1.articleType.typeName = p2.articleType.typeName
  AND p1.brandName = p2.brandName
;
""",
    "SE8": """
WITH product_selection AS (
  SELECT *
  FROM read_parquet('styles_details.parquet')
  WHERE true
    AND character_length(productDescriptors.description.value) >= 3000
)
SELECT
  id || '-' || id as id
FROM product_selection;
""",
    "SE9": """
WITH product_selection AS (
  SELECT *
  FROM read_parquet('styles_details.parquet')
  WHERE true
    AND baseColour IN ('Black', 'Blue', 'Red', 'White', 'Orange', 'Green')
    AND colour1 = ''
    AND colour2 = ''
    AND price < 800
)
SELECT p1.id || '-' || p2.id AS id
FROM product_selection p1
JOIN product_selection p2
  ON p1.id != p2.id
  AND p1.baseColour = p2.baseColour
  AND p1.articleType.typeName = p2.articleType.typeName;
""",
    "SE10": """
WITH shoes AS (
  SELECT id, baseColour as color, price, brandName
  FROM read_parquet('styles_details.parquet')
  WHERE true
    AND masterCategory.typeName = 'Footwear'
    AND price <= 1000
),
lower AS (
  SELECT id, baseColour as color, price, brandName
  FROM read_parquet('styles_details.parquet')
  WHERE true
    AND masterCategory.typeName = 'Apparel' AND subCategory.typeName = 'Bottomwear'
    AND price <= 1000
),
upper AS (
  SELECT id, baseColour as color, price, brandName
  FROM read_parquet('styles_details.parquet')
  WHERE true
    AND masterCategory.typeName = 'Apparel' AND subCategory.typeName = 'Topwear'
    AND price <= 1000
)
SELECT
  shoes.id || '-' || lower.id || '-' || upper.id AS id
FROM shoes
JOIN lower ON shoes.color = lower.color AND shoes.brandName = lower.brandName
JOIN upper ON lower.color = upper.color AND lower.brandName = upper.brandName
WHERE true
  AND shoes.color IN ('Black', 'Blue', 'Red', 'White')
;
""",
    "SE11": """
WITH shoes AS (
  SELECT
    id,
    brandName as brand,
    price,
    productDisplayName as title,
    productDescriptors.description.value as description
  FROM read_parquet('styles_details.parquet')
  WHERE true
    AND masterCategory.typeName = 'Footwear'
    AND baseColour = 'Black'
),
lower AS (
  SELECT
    id,
    brandName as brand,
    price,
    productDisplayName as title,
    productDescriptors.description.value as description
  FROM read_parquet('styles_details.parquet')
  WHERE true
    AND masterCategory.typeName = 'Apparel'
    AND subCategory.typeName = 'Bottomwear'
    AND articleType.typeName <> 'Swimwear'
    AND baseColour = 'Black'
),
upper AS (
  SELECT
    id,
    brandName as brand,
    price,
    productDisplayName as title,
    productDescriptors.description.value as description
  FROM read_parquet('styles_details.parquet')
  WHERE true
    AND masterCategory.typeName = 'Apparel'
    AND subCategory.typeName = 'Topwear'
    AND articleType.typeName <> 'Swimwear'
    AND baseColour = 'Black'
),
accessories AS (
  SELECT
    id,
    brandName as brand,
    price,
    productDisplayName as title,
    productDescriptors.description.value as description
  FROM read_parquet('styles_details.parquet')
  WHERE true
    AND masterCategory.typeName = 'Accessories'
    AND subCategory.typeName IN ('Watches', 'Jewellery', 'Bags')
    AND price <= 500
)
SELECT
  shoes.id || '-' || lower.id || '-' || upper.id || '-' || accessories.id AS id
FROM shoes
JOIN lower ON shoes.brand = lower.brand
JOIN upper ON lower.brand = upper.brand
JOIN accessories ON upper.brand = accessories.brand
;
""",
    "SE12": """
SELECT json_object('id', id, 'brand', lower(brandName), 'category', lower(masterCategory.typeName)) as id
FROM read_parquet('styles_details.parquet')
WHERE lower(brandName) in ('adidas', 'puma');
""",
    "SE13": """
SELECT id
FROM read_parquet('styles_details.parquet')
WHERE true
  AND gender = 'Men'
  AND usage = 'Sports'
  AND articleType.typeName = 'Tshirts'
  AND (baseColour = 'Blue' OR baseColour = 'Black')
  AND 'Short Sleeves' IN articleAttributes['Sleeve Length']
  AND 'Round Neck' IN articleAttributes['Neck']
  AND 'Striped' IN articleAttributes['Pattern']
  AND season <> 'Winter'
;
""",
    "SE14": """
SELECT id as id
FROM read_parquet('styles_details.parquet') as styles_details
WHERE styles_details.articleType.typeName = 'Socks'
  AND styles_details.baseColour = 'White'
  AND styles_details.price < 130
;
""",
}
QUERIES = list(GOLD)
METRIC = {"SE1": "f1", "SE2": "f1", "SE3": "ari", "SE4": "ari", "SE5": "ari", "SE6": "ari", "SE7": "f1", "SE8": "f1", "SE9": "f1", "SE10": "f1", "SE11": "f1", "SE12": "f1", "SE13": "f1", "SE14": "f1"}
MODALITIES = {"SE1": ['text'], "SE2": ['image'], "SE3": ['text'], "SE4": ['image'], "SE5": ['text'], "SE6": ['image'], "SE7": ['text'], "SE8": ['text', 'image'], "SE9": ['image'], "SE10": ['image'], "SE11": ['text', 'image'], "SE12": ['text', 'image'], "SE13": ['image', 'text'], "SE14": ['image', 'text', 'tabular']}


_TRUTH = {}


def ground_truth(q):
    """SemBench's ground truth of q: a set of id strings (F1), or {id: category} (ARI)."""
    if q not in _TRUTH:
        import duckdb
        con = duckdb.connect()
        con.execute(f"SET file_search_path = '{DATA}'")
        rows = con.execute(GOLD[q]).fetchall()
        if METRIC[q] == "ari":
            _TRUTH[q] = {str(r[0]): r[1] for r in rows}
        elif q == "SE12":
            import json
            _TRUTH[q] = {_se12(json.loads(r[0])) for r in rows}
        else:
            _TRUTH[q] = {str(r[0]) for r in rows}
    return _TRUTH[q]


def _se12(d):
    return (str(d.get("id")).strip(), str(d.get("brand") or "").strip().lower(),
            str(d.get("category") or "").strip().lower())


def _ids(rows):
    """The result ids as SemBench writes them: one id, or the ids of a pair or outfit joined by -."""
    return {"-".join(str(v) for v in (row if isinstance(row, (list, tuple)) else [row]))
            for row in rows}


def _f1(got, truth):
    tp = len(got & truth)
    p = tp / len(got) if got else 0.0
    r = tp / len(truth) if truth else 0.0
    return 2 * p * r / (p + r) if p + r else 0.0


def quality(q, rows):
    """SemBench's metric of q for a result given as rows: [id] (SE1, SE2, SE13, SE14), [id,
    category] (SE3 to SE6), the ids of a pair or outfit (SE7 to SE11), [id, brand, category]
    (SE12)."""
    if rows is None:
        return None
    truth = ground_truth(q)
    if METRIC[q] == "ari":
        from sklearn.metrics import adjusted_rand_score
        got = {str(r[0]): r[1] for r in rows}
        common = sorted(set(got) & set(truth))
        if not common:
            return 0.0
        return adjusted_rand_score([truth[i] for i in common], [str(got[i]) for i in common])
    if q == "SE12":
        return _f1({_se12({"id": r[0], "brand": r[1], "category": r[2]}) for r in rows}, truth)
    return _f1(_ids(rows), truth)


if __name__ == "__main__" and sys.argv[1:] == ["truth"]:
    for q in QUERIES:
        print(q, METRIC[q], MODALITIES[q], len(ground_truth(q)))
