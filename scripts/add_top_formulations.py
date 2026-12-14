#!/usr/bin/env python3
"""
Script to generate product_matches.json entries for top unreconciled formulations.

Usage:
    python3 scripts/add_top_formulations.py --dry --top 5
    python3 scripts/add_top_formulations.py --wet --top 10
    python3 scripts/add_top_formulations.py --dry --output /tmp/new_matches.json
"""

import argparse
import json
import os
import re
import time
import shutil
from collections import defaultdict

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, 'data')
MATCHES_PATH = os.path.join(DATA_DIR, 'product_matches.json')


def clean_ingredients(ingr):
    """Clean up ingredient string."""
    if not ingr:
        return ""
    ingr = re.sub(r'^(?:Composição|Composition|Ingredientes|Ingredients):?\s*', '', ingr, flags=re.I)
    ingr = ingr.rstrip(' .…')
    return ingr.strip()


def clean_nutrition(nutri):
    """Clean up nutrition string."""
    if not nutri:
        return ""
    return nutri.strip()


def generate_formulation_id(brand, name, existing_ids):
    """Generate a unique formulation ID."""
    # Normalize
    b = re.sub(r'[^a-z0-9]', '_', brand.lower()).strip('_')
    n = re.sub(r'[^a-z0-9]', '_', name.lower()).strip('_')
    b = re.sub(r'_+', '_', b)
    n = re.sub(r'_+', '_', n)
    
    base_id = f"{b}_{n}"
    # Make sure it's unique
    if base_id not in existing_ids:
        return base_id
    
    # Add suffix if needed
    counter = 2
    while f"{base_id}_{counter}" in existing_ids:
        counter += 1
    return f"{base_id}_{counter}"


def get_existing_formulation_ids():
    """Get all existing formulation IDs from product_matches.json."""
    if not os.path.exists(MATCHES_PATH):
        return set()
    try:
        with open(MATCHES_PATH, 'r', encoding='utf-8') as f:
            matches = json.load(f)
        return set(matches.keys())
    except:
        return set()


def load_audit_data():
    """Load the top metadata audit file."""
    audit_path = os.path.join(DATA_DIR, 'audit', 'top_metadata_audit.json')
    if not os.path.exists(audit_path):
        return []
    with open(audit_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def load_retailer_data(retailer, category):
    """Load product data for a retailer and category."""
    path = os.path.join(DATA_DIR, f'{retailer}_{category}_full.json')
    if not os.path.exists(path):
        return []
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def find_product_by_pid(retailer, pid, category):
    """Find a product by PID in retailer data."""
    products = load_retailer_data(retailer, category)
    for p in products:
        if str(p.get('pid')) == str(pid):
            return p
    return None


def group_unreconciled_by_formulation(audit_data, category):
    """Group unreconciled items by brand and name (likely same formulation)."""
    unreconciled = [
        x for x in audit_data 
        if x['category'] == category and 'unreconciled' in x.get('flags', '')
    ]
    
    # Group by brand + name
    groups = defaultdict(list)
    for item in unreconciled:
        key = (item['brand'], item['name'])
        groups[key].append(item)
    
    return groups


def create_formulation_entry(group_key, items, all_products_data, category):
    """Create a formulation entry for a group of items."""
    brand, name = group_key
    
    # Collect all PIDs by retailer
    retailer_pids = defaultdict(list)
    for item in items:
        ret = item['retailer'].lower()
        retailer_pids[ret].append(item['pid'])
    
    # Get verified data from first item
    first_item = items[0]
    first_ret = first_item['retailer'].lower()
    first_pid = first_item['pid']
    
    prod = find_product_by_pid(first_ret, first_pid, category)
    if not prod:
        return None
    
    ingr = clean_ingredients(prod.get('ingredients', ''))
    nut = clean_nutrition(prod.get('nutrition_raw', ''))
    classification = prod.get('classification', 'Completo')
    
    # Determine life stage from name
    life_stage = None
    name_lower = name.lower()
    if any(k in name_lower for k in ['kitten', 'júnior', 'junior', 'gatinho', 'filhote', 'crescimento']):
        life_stage = 'kitten'
    elif any(k in name_lower for k in ['esterilizado', 'esterilizada', 'neutered', 'castrado', 'castrada']):
        life_stage = 'neutered'
    elif any(k in name_lower for k in ['adulto', 'adult']):
        life_stage = 'adult'
    
    return {
        'brand': brand,
        'name': name,
        'category': category,
        'retailer_pids': dict(retailer_pids),
        'verified': {
            'ingredients': ingr,
            'nutrition_raw': nut,
            'classification': classification
        },
        'life_stage': life_stage,
        'score': items[0]['score']
    }


def generate_entries(category, top_n=10, output=None):
    """Generate formulation entries for top unreconciled products."""
    audit_data = load_audit_data()
    groups = group_unreconciled_by_formulation(audit_data, category)
    
    # Sort groups by score
    sorted_groups = sorted(
        groups.items(),
        key=lambda x: x[1][0]['score'],
        reverse=True
    )[:top_n]
    
    # Get existing IDs to avoid conflicts
    existing_ids = get_existing_formulation_ids()
    
    entries = []
    for group_key, items in sorted_groups:
        entry = create_formulation_entry(group_key, items, None, category)
        if entry:
            # Generate ID
            brand = entry['brand']
            name = entry['name']
            fid = generate_formulation_id(brand, name, existing_ids)
            existing_ids.add(fid)
            
            # Create the full entry
            full_entry = {
                'category': entry['category'],
                'brand': entry['brand'],
                'line': '',  # Can be filled in later
                'description': entry['name'],
                'life_stage': entry['life_stage'],
                'verified': entry['verified'],
                'retailer_matches': entry['retailer_pids'],
                'notes': f"Added from audit - top unreconciled (score: {entry['score']}). Verify against manufacturer."
            }
            
            entries.append((fid, full_entry))
    
    if output:
        # Write to output file
        output_data = {fid: entry for fid, entry in entries}
        with open(output, 'w', encoding='utf-8') as f:
            json.dump(output_data, f, indent=2, ensure_ascii=False)
        print(f"✅ Generated {len(entries)} entries to {output}")
    
    return entries


def append_to_matches(entries, backup=True):
    """Append new entries to product_matches.json."""
    if backup and os.path.exists(MATCHES_PATH):
        backup_path = MATCHES_PATH + '.backup.' + str(int(time.time()))
        shutil.copy(MATCHES_PATH, backup_path)
        print(f"✅ Created backup: {backup_path}")
    
    # Load existing
    existing = {}
    if os.path.exists(MATCHES_PATH):
        with open(MATCHES_PATH, 'r', encoding='utf-8') as f:
            existing = json.load(f)
    
    # Add new entries
    for fid, entry in entries:
        existing[fid] = entry
    
    # Save
    with open(MATCHES_PATH, 'w', encoding='utf-8') as f:
        json.dump(existing, f, indent=2, ensure_ascii=False)
    
    print(f"✅ Added {len(entries)} entries to {MATCHES_PATH}")
    return existing


def main():
    parser = argparse.ArgumentParser(description='Generate product_matches.json entries for top unreconciled formulations')
    parser.add_argument('--dry', action='store_true', help='Generate for dry food')
    parser.add_argument('--wet', action='store_true', help='Generate for wet food')
    parser.add_argument('--both', action='store_true', help='Generate for both')
    parser.add_argument('--top', type=int, default=10, help='Number of top products to process (default: 10)')
    parser.add_argument('--output', type=str, help='Output file path (instead of printing)')
    parser.add_argument('--append', action='store_true', help='Append directly to product_matches.json')
    args = parser.parse_args()
    
    categories = []
    if args.dry or args.both:
        categories.append('dry')
    if args.wet or args.both:
        categories.append('wet')
    if not categories:
        categories = ['dry', 'wet']
    
    all_entries = []
    for cat in categories:
        print(f"\n{'='*60}")
        print(f"Processing {cat.upper()} food...")
        print(f"{'='*60}")
        entries = generate_entries(cat, args.top, args.output)
        all_entries.extend(entries)
        
        if not args.output and not args.append:
            # Print entries
            for fid, entry in entries:
                print(f"\n// Formulation ID: {fid}")
                print(f"// Brand: {entry['brand']}")
                print(f"// Score: {entry.get('notes', '')}")
                print(json.dumps({fid: entry}, indent=2, ensure_ascii=False))
    
    if args.append:
        append_to_matches(all_entries)
    
    print(f"\n✅ Total entries generated: {len(all_entries)}")
    if all_entries:
        print(f"Next steps:")
        print(f"  1. Review the generated entries above")
        print(f"  2. Run with --append to add them to product_matches.json")
        print(f"  3. Or save to a file with --output /path/to/file.json")
        print(f"  4. Then run: python3 refresh.py --skip-scrape")


if __name__ == '__main__':
    import time
    import shutil
    main()
