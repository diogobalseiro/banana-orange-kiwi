#!/usr/bin/env python3
"""
Audit Top-Scoring Dry & Wet Cat Foods for Store Metadata Discrepancies.

Identifies unreconciled top formulations and cross-retailer conflicts
so they can be verified against manufacturer packaging in data/product_matches.json.

Usage:
    python3 scripts/audit_top_metadata.py
"""

import csv
import json
import os
import re
from collections import defaultdict

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, 'data')
AUDIT_DIR = os.path.join(DATA_DIR, 'audit')
os.makedirs(AUDIT_DIR, exist_ok=True)


def normalize_key(brand, name):
    b = re.sub(r'[^a-z0-9]', '', (brand or '').lower())
    n = (name or '').lower()
    
    # Detect life stage from name
    life_stage = 'adult'  # default
    if any(k in n for k in ['kitten', 'júnior', 'junior', 'gatinho', 'filhote', 'crescimento', 'baby']):
        life_stage = 'kitten'
    elif any(k in n for k in ['esterilizado', 'esterilizada', 'neutered', 'castrado', 'castrada', 'sterilised', 'sterilized']):
        life_stage = 'neutered'
    
    # Strip pack size / retailer boilerplate
    n = re.sub(r'\b\d+(?:[.,]\d+)?\s*(?:k?g|ml|l|un)\b', '', n)
    n = re.sub(r'\b(?:ração|racao|comida\s+h[úu]mida|para\s+gato|gatos?|adulto|j[úu]nior|junior|kitten|esterilizado|sem\s+cereais)\b', '', n)
    n = re.sub(r'[^a-z0-9]', '', n)
    return f"{b}:{n[:35]}:{life_stage}"


def get_nutri_val(p, key):
    nut = p.get('nutrition_parsed') or {}
    val = nut.get(key)
    if isinstance(val, dict):
        return val.get('value')
    return val


def audit_category(cat, min_score=20):
    items = []
    for ret in ['continente', 'zu', 'zooplus']:
        path = os.path.join(DATA_DIR, f'{ret}_{cat}_full.json')
        if not os.path.exists(path):
            continue
        with open(path, 'r', encoding='utf-8') as f:
            for p in json.load(f):
                if p.get('is_ranked') and p.get('score') is not None and p['score'] >= min_score:
                    items.append((ret, p))

    items.sort(key=lambda x: x[1]['score'], reverse=True)

    # Group by formulation_id first (most accurate), then by normalized name
    # This ensures we only compare products that are actually the same formulation
    formulation_groups = defaultdict(list)
    name_groups = defaultdict(list)
    
    for ret, p in items:
        fid = p.get('formulation_id') or p.get('fid')
        if fid:
            formulation_groups[fid].append((ret, p))
        else:
            # Fall back to name-based grouping for unreconciled products
            key = normalize_key(p.get('brand'), p.get('name'))
            name_groups[key].append((ret, p))

    audit_rows = []
    for ret, p in items:
        ingr = p.get('ingredients') or ''
        flags = []
        if not p.get('is_reconciled'):
            flags.append('unreconciled')
        if ingr.endswith('...') or ingr.endswith('…'):
            flags.append('truncated_ingredients')
        if p.get('has_material_conflict'):
            flags.append('material_conflict')

        # Check cross-store discrepancies only for products with the same formulation_id
        fid = p.get('formulation_id') or p.get('fid')
        if fid and fid in formulation_groups:
            siblings = formulation_groups[fid]
            # Only check if there are siblings from different retailers
            retailers = set(r for r, _ in siblings)
            if len(retailers) > 1:
                prots = {get_nutri_val(sp, 'protein') for _, sp in siblings if get_nutri_val(sp, 'protein') is not None}
                fats = {get_nutri_val(sp, 'fat') for _, sp in siblings if get_nutri_val(sp, 'fat') is not None}
                if len(prots) > 1 and (max(prots) - min(prots)) >= 2.0:
                    flags.append(f'cross_store_protein_diff({sorted(prots)})')
                if len(fats) > 1 and (max(fats) - min(fats)) >= 2.0:
                    flags.append(f'cross_store_fat_diff({sorted(fats)})')
        # For unreconciled products, also check name-based grouping
        elif not fid:
            key = normalize_key(p.get('brand'), p.get('name'))
            siblings = name_groups.get(key, [])
            if len(siblings) > 1:
                # Be more conservative with unreconciled products
                # Only flag if the name is EXACTLY the same (not just normalized)
                exact_name = p.get('name', '')
                exact_siblings = [(r, sp) for r, sp in siblings if sp.get('name', '') == exact_name]
                if len(exact_siblings) > 1:
                    prots = {get_nutri_val(sp, 'protein') for _, sp in exact_siblings if get_nutri_val(sp, 'protein') is not None}
                    fats = {get_nutri_val(sp, 'fat') for _, sp in exact_siblings if get_nutri_val(sp, 'fat') is not None}
                    if len(prots) > 1 and (max(prots) - min(prots)) >= 2.0:
                        flags.append(f'cross_store_protein_diff({sorted(prots)})')
                    if len(fats) > 1 and (max(fats) - min(fats)) >= 2.0:
                        flags.append(f'cross_store_fat_diff({sorted(fats)})')

        if flags:
            audit_rows.append({
                'category': cat,
                'retailer': ret,
                'pid': p.get('pid'),
                'score': p.get('score'),
                'brand': p.get('brand'),
                'name': p.get('name'),
                'protein': get_nutri_val(p, 'protein'),
                'fat': get_nutri_val(p, 'fat'),
                'ash': get_nutri_val(p, 'ash'),
                'fiber': get_nutri_val(p, 'fiber'),
                'carbs': p.get('carbs'),
                'flags': '; '.join(flags),
                'pdp_url': p.get('pdp_url'),
                'ingredients_preview': ingr[:220],
            })

    return len(items), audit_rows


def main():
    all_rows = []
    for cat, cutoff in [('dry', 20), ('wet', 15)]:
        total_top, rows = audit_category(cat, min_score=cutoff)
        unrec = sum(1 for r in rows if 'unreconciled' in r['flags'])
        cross = sum(1 for r in rows if 'cross_store_' in r['flags'])
        print(f"[{cat.upper()}] Top items (score >= {cutoff}): {total_top} | Needs verification: {len(rows)} (unreconciled={unrec}, cross_store_diff={cross})")
        all_rows.extend(rows)

    out_csv = os.path.join(AUDIT_DIR, 'top_metadata_audit.csv')
    out_json = os.path.join(AUDIT_DIR, 'top_metadata_audit.json')

    if all_rows:
        with open(out_csv, 'w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
            writer.writeheader()
            writer.writerows(all_rows)
    with open(out_json, 'w', encoding='utf-8') as f:
        json.dump(all_rows, f, ensure_ascii=False, indent=2)

    print(f"Saved {len(all_rows)} audit items to {out_csv}")


if __name__ == '__main__':
    main()
