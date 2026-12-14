import re
from .evidence import normalize_nutrients, validate_composition, check_scoring_readiness, extract_first_ingredient, extract_total_meat_percentage, check_has_organs, FieldStatus

ANIMAL_SPECIES_MAP = {
    'chicken': [r'\bfrango\b', r'\bgalinha\b'],
    'turkey': [r'\bperu\b'],
    'duck': [r'\bpato\b'],
    'beef': [r'\bvaca\b', r'\bbovino\b', r'\bvitela\b'],
    'lamb': [r'\bborrego\b', r'\bcordeiro\b', r'\bovino\b'],
    'pork': [r'\bporco\b', r'\bsu[íi]no\b', r'\bjavali\b'],
    'rabbit': [r'\bcoelho\b'],
    'venison': [r'\bveado\b', r'\bcervo\b'],
    'salmon': [r'\bsalm[ãa]o\b'],
    'herring': [r'\barenque\b'],
    'mackerel': [r'\bcavala\b', r'\bsarda\b'],
    'sardine': [r'\bsardinha\b'],
    'tuna': [r'\batum\b'],
    'trout': [r'\btruta\b'],
    'cod_whitefish': [r'\bbacalhau\b', r'\bpescada\b', r'\bpeixe branco\b', r'\bescamudo\b'],
    'egg': [r'\bovos?\b'],
}

def assess_formula_complexity(ingr_clean_text):
    """Assess dry formula complexity by composition ingredient count and distinct animal protein species."""
    if not ingr_clean_text:
        return 0, 0, 0, False, False

    comp_only = re.split(
        r'\b(?:Aditivos(?:\s+nutricionais|\s+tecnol[óo]gicos)?|Energia\s+por\s+kg|Constituintes\s+anal[íi]ticos)\b',
        ingr_clean_text,
        maxsplit=1,
        flags=re.I
    )[0]
    parts = [x.strip() for x in re.split(r',(?![^()]*\))', comp_only) if x.strip()]
    comp_count = len(parts)

    # Exclude pure extracted oils/fats so a clean monoprotein + 1% salmon oil isn't penalized as multi-species
    protein_text = re.sub(r'\b(?:[óo]leo|gordura|banha)\s+de\s+[a-záàâãéêíóôõúç]+', '', comp_only.lower(), flags=re.I)
    species_count = sum(
        1 for patterns in ANIMAL_SPECIES_MAP.values()
        if any(re.search(pat, protein_text, re.I) for pat in patterns)
    )

    is_simple = (0 < comp_count <= 12) and (species_count <= 2)
    is_extreme = (species_count >= 5) or (comp_count >= 35)
    penalty = 0
    if species_count >= 5:
        penalty += 27
    elif species_count == 4:
        penalty += 9
    elif species_count == 3:
        penalty += 3

    if comp_count >= 35:
        penalty += 21
    elif comp_count >= 25:
        penalty += 12
    elif comp_count >= 18:
        penalty += 6

    return comp_count, species_count, penalty, is_extreme, is_simple

def parse_dry_nutrition(nutri_text):
    return normalize_nutrients(nutri_text, category='dry')

def get_dry_carb_band(carbs):
    if carbs is None:
        return 'N/D'
    if carbs <= 15.0:
        return '<=15% (Baixo / Ideal)'
    elif carbs <= 25.0:
        return '15-25% (Moderado)'
    elif carbs <= 35.0:
        return '25-35% (Elevado)'
    else:
        return '>35% (Muito Alto)'

def score_dry_product(p):
    name = p.get('name') or ''
    brand = p.get('brand') or ''
    desc = p.get('description') or ''
    ingr = p.get('ingredients') or ''
    nutri_raw = p.get('nutrition_raw') or ''

    text_to_check = f"{name} {desc} {ingr} {nutri_raw}".lower()
    name_lower = name.lower()

    # Non-food items or supplements mistakenly crawled into food categories
    non_food_markers = ['arranhador', 'tapete para', 'comedouro', 'bebedouro', 'brinquedo', 'suplemento', 'megaderm']
    if any(k in name_lower for k in non_food_markers):
        return None, None

    # Classification check: exclude complementary dry products (snacks, treats)
    is_complementary = False
    if 'alimento complementar' in text_to_check or 'snack' in text_to_check:
        if 'alimento completo' not in text_to_check and '100% completo' not in text_to_check:
            is_complementary = True

    if is_complementary or p.get('classification') in ['Complementar', 'complementary']:
        return None, None

    # Target demographics
    is_kitten = any(k in f"{name_lower} {desc.lower()}" for k in ['júnior', 'junior', 'kitten', 'gatinho', 'filhote', 'crescimento'])
    is_sterilised = any(s in f"{name_lower} {desc.lower()}" for s in ['esterilizado', 'esterilizada', 'esterilizados', 'esterilizadas', 'sterilised', 'sterilized', 'neutered', 'castrado', 'castrada', 'castrados'])

    # 1. Composition Validation
    comp_eval = validate_composition(ingr)
    has_valid_composition = (comp_eval['status'] == FieldStatus.VALID)

    first_ingr = None
    first_is_fresh_animal = False
    first_is_dehydrated_animal = False
    first_is_vague_animal = False
    first_is_plant = False
    meat_pct = None
    is_grain_free = None
    has_grains = False
    has_cheap_grains = None
    has_quality_grains = None
    has_corn_gluten = None
    has_colorants = None
    has_sugar = None
    has_artificial_preservatives = None
    is_fractionated = None
    comp_count = 0
    species_count = 0
    complexity_penalty = 0
    is_extreme_complexity = False
    is_simple_formula = False

    if has_valid_composition:
        ingr_clean_text = comp_eval['text']
        ingr_lower = ingr_clean_text.lower()
        comp_count, species_count, complexity_penalty, is_extreme_complexity, is_simple_formula = assess_formula_complexity(ingr_clean_text)

        # First ingredient check
        first_ingr = extract_first_ingredient(ingr_clean_text)
        if first_ingr:
            first_lower = first_ingr.lower()

            animal_terms = [
                'frango', 'salmão', 'salmao', 'peru', 'vaca', 'carne', 'peixe', 'atum', 'borrego', 'aves', 'pato',
                'coelho', 'javali', 'sardinha', 'arenque', 'truta', 'veado', 'cordeiro', 'vitela', 'bovino', 'porco',
                'suíno', 'bacalhau', 'galinha', 'cavala', 'pescada', 'anchova', 'codorniz', 'caça', 'cervo', 'ovo', 'ovos'
            ]
            fresh_terms = ['fresco', 'fresca', 'desossado', 'desossada', 'frescos', 'frescas', 'cru', 'crua', 'crus', 'cruas']
            plant_terms = [
                'milho', 'trigo', 'cereais', 'arroz', 'ervilha', 'batata', 'farinha de trigo', 'farinha de milho',
                'glúten', 'proteína vegetal', 'cevada', 'aveia', 'polpa de beterraba', 'soja', 'tapioca', 'lentilhas',
                'grão-de-bico', 'alfafa'
            ]

            if any(f in first_lower for f in fresh_terms) and any(a in first_lower for a in animal_terms):
                first_is_fresh_animal = True
            elif any(v in first_lower for v in ['subprodutos', 'derivados de carne', 'carne e subprodutos', 'carnes e subprodutos', 'subprodutos animais', 'farinha de subprodutos']):
                first_is_vague_animal = True
            elif any(d in first_lower for d in ['desidratad', 'farinha de', 'proteína de aves', 'proteína de frango', 'proteína de salmão', 'proteína desidratada', 'proteínas desidratadas']) and any(a in first_lower for a in animal_terms):
                first_is_dehydrated_animal = True
            elif any(a in first_lower for a in animal_terms) and not any(p in first_lower for p in ['proteína de ervilha', 'proteína de batata', 'amido']):
                first_is_dehydrated_animal = True
            elif any(p in first_lower for p in plant_terms):
                first_is_plant = True

        # Total animal / meat percentage match
        meat_pct = extract_total_meat_percentage(ingr_clean_text)

        # Grains & Starches - Factual composition is strictly authoritative
        # Strip negated marketing claims like "0% cereais", "sem milho", "isento de trigo", "sem adição de cereais"
        neg_grain_pat = r'\b(?:0%|zero%?|sem|isento\s+de|não\s+contém|nao\s+contem|livre\s+de)\s+(?:adição\s+de\s+|adicao\s+de\s+|de\s+)?(?:cereais|grãos|graos|glúten|gluten|trigo|milho|arroz|aveia|soja)(?:\s*(?:,|nem|ou|e)\s*(?:adição\s+de\s+|adicao\s+de\s+|de\s+)?(?:trigo|milho|arroz|aveia|soja|cereais|glúten|gluten|grãos|graos))*\b'
        clean_grain_text = re.sub(neg_grain_pat, '', ingr_lower, flags=re.I)

        # Word boundaries eliminate substring collisions (e.g. tomilho -> milho)
        has_grains = bool(re.search(r'\b(?:trigo|milho|arroz|aveia|cevada|centeio|cereais|glúten|gluten|espelta|sorgo)\b', clean_grain_text, re.I))
        is_grain_free = not has_grains

        has_cheap_grains = bool(re.search(r'\b(?:trigo|milho|farinha\s+de\s+trigo|farinha\s+de\s+milho|cevada\s+cervejeira|glúten\s+de\s+milho|gluten\s+de\s+milho|glúten\s+de\s+trigo|gluten\s+de\s+trigo)\b', clean_grain_text, re.I))
        has_quality_grains = bool(re.search(r'\b(?:aveia|cevada\s+integral|arroz\s+integral|centeio)\b', clean_grain_text, re.I))

        has_corn_gluten = bool(re.search(r'\b(?:glúten\s+de\s+milho|gluten\s+de\s+milho|proteína\s+de\s+milho|proteina\s+de\s+milho|glúten|gluten)\b', ingr_lower, re.I))
        if has_corn_gluten and any(neg in ingr_lower for neg in [
            'sem glúten', 'sem gluten', 'isento de glúten', 'isento de gluten', 'zero glúten', 'gluten free',
            'não contém glúten', 'nao contem gluten', 'sem adição de glúten', 'sem adicao de gluten'
        ]):
            has_corn_gluten = False

        has_colorants = any(c in ingr_lower for c in ['corantes', 'corante', 'óxido de ferro', 'oxido de ferro', 'tartrazina', 'dióxido de titânio'])
        if has_colorants and any(neg in ingr_lower for neg in [
            'sem corante', 'sem corantes', 'não contém corante', 'não contém corantes', 'nao contem corante', 'nao contem corantes',
            'isento de corante', 'isento de corantes', 'sem adição de corante', 'sem adição de corantes', 'sem adicao de corantes'
        ]):
            has_colorants = False

        clean_sugar_text = re.sub(r'\b(?:fibra\s+de\s+)?cana-de-a[çc][úu]car\b', '', ingr_lower, flags=re.I)
        has_sugar = any(s in clean_sugar_text for s in ['açúcar', 'açucares', 'açúcares', 'açucar', 'sacarose', 'xarope', 'caramelo', 'dextrose', 'melaço'])
        if has_sugar and any(neg in clean_sugar_text for neg in [
            'sem açúcar', 'sem açucares', 'sem açúcares', 'sem acucar', 'não contém açúcar', 'não contém açúcares',
            'nao contem acucar', 'nao contem acucares', 'sem adição de açúcar', 'sem adição de açúcares',
            'sem adicao de acucar', 'sem adicao de acucares', 'sem açúcares adicionados', 'sem acucares adicionados',
            '0% açúcar', '0% açúcares', 'isento de açúcar', 'isento de açúcares'
        ]):
            has_sugar = False

        has_artificial_preservatives = bool(re.search(r'\b(?:bha|bht|galato\s+de\s+propilo|butil-hidroxianisol|butil-hidroxitolueno|etoxiquina|ethoxyquin|e320|e321|e310)\b', text_to_check, re.I))
        if has_artificial_preservatives and any(neg in text_to_check for neg in ['sem bha', 'sem bht', 'sem conservantes artificiais', 'isento de conservantes artificiais']):
            has_artificial_preservatives = False

        # Fractionation
        legume_starch_markers = [
            'proteína de ervilha', 'proteina de ervilha', 'amido de ervilha', 'farinha de ervilha', 'fibra de ervilha',
            'proteína de batata', 'proteina de batata', 'amido de batata', 'flocos de batata', 'batata desidratada', 'farinha de batata',
            'tapioca', 'amido de mandioca', 'grão-de-bico', 'grao-de-bico', 'lentilhas', 'farinha de favas'
        ]
        split_matches = [m for m in legume_starch_markers if m in ingr_lower]
        fractionation_count = len(split_matches)
        has_pea_protein_early = any(p in ingr_lower[:140] for p in ['proteína de ervilha', 'proteina de ervilha', 'proteína de batata', 'proteina de batata', 'amido de ervilha', 'amido de batata'])
        is_fractionated = fractionation_count >= 2 or has_pea_protein_early

    # Functional additives
    has_urinary_support = any(u in text_to_check for u in ['arando', 'mirtilo', 'cranberry', 'dl-metionina', 'metionina', 'saúde urinária', 'trato urinário', 'controlo de ph'])
    has_taurine = any(t in text_to_check for t in ['taurina', 'taurine'])
    has_marine_omega = bool(re.search(r'\b(?:epa|dha)\b', text_to_check, re.I)) or any(o in text_to_check for o in ['óleo de salmão', 'oleo de salmao', 'óleo de peixe', 'oleo de peixe', 'ómega-3', 'omega-3', 'salmon oil', 'fish oil', 'óleo de escamudo'])
    has_organs = check_has_organs(ingr_clean_text) if has_valid_composition else False

    # 2. Parse analytical components using Evidence Contract
    nutri = normalize_nutrients(nutri_raw, category='dry')
    p['nutrition_parsed'] = nutri

    # 3. Check Scoring Readiness Gate
    temp_p = dict(p)
    temp_p['classification'] = 'complete'
    temp_p['nutrition_normalized'] = nutri
    is_ready, unranked_reasons = check_scoring_readiness(temp_p, category='dry')

    score = None
    tier = 'Não classificado (Dados insuficientes)'
    val_ratio = None
    pkg = p.get('unit_price_kg')
    try:
        pkg = float(pkg) if pkg is not None else None
    except (ValueError, TypeError):
        pkg = None

    # Carbohydrate calculation (declared or estimated under EU 767/2009 reference moisture)
    carbs = nutri.get('carbs_nfe')
    carbs_is_estimated = False
    if carbs is None:
        prot_v = nutri.get('protein', {}).get('value')
        fat_v = nutri.get('fat', {}).get('value')
        ash_v = nutri.get('ash', {}).get('value')
        fib_v = nutri.get('fiber', {}).get('value')
        if all(v is not None for v in [prot_v, fat_v, ash_v, fib_v]):
            carbs = round(max(0.0, 100.0 - (prot_v + fat_v + ash_v + fib_v + 8.0)), 1)
            carbs_is_estimated = True

    if carbs is not None:
        cb_label = get_dry_carb_band(carbs)
        cb = f"{cb_label} (Est.)" if carbs_is_estimated else cb_label
    else:
        cb = 'N/D'

    score_breakdown = []
    if is_ready:
        score = 0
        score_breakdown.append(['Base inicial', 0])

        def add_pts(label, pts):
            nonlocal score
            if pts != 0:
                score += pts
                score_breakdown.append([label, pts])

        # 1. First ingredient scoring
        if first_is_fresh_animal:
            add_pts('1º ingrediente: carne/peixe fresco', 54)
        elif first_is_dehydrated_animal:
            add_pts('1º ingrediente: carne/peixe desidratado', 42)
        elif first_is_vague_animal:
            add_pts('1º ingrediente: subprodutos animais vagos', -30)
        elif first_is_plant:
            add_pts('1º ingrediente: origem vegetal/cereal', -75)
        else:
            add_pts('1º ingrediente não identificado como carne', -30)

        # Total meat percentage
        if meat_pct and meat_pct >= 65:
            add_pts(f'Teor elevado de carne ({meat_pct}%)', 36)
        elif meat_pct and meat_pct >= 40:
            add_pts(f'Bom teor de carne ({meat_pct}%)', 18)

        # Organ meats & formula simplicity bonus
        if has_organs:
            add_pts('Contém miudezas nobres', 12)
        if is_simple_formula:
            add_pts(f'Fórmula simples e limpa ({comp_count} ingr., {species_count} esp.)', 15)

        # 2. Grain, Starch & Fractionation scoring
        if is_grain_free:
            add_pts('Sem cereais (Grain-Free)', 30)
            if is_fractionated:
                add_pts('Amidos/proteínas vegetais fracionadas', -42)
            elif fractionation_count == 1:
                add_pts('1 amido/leguminosa fracionada', -6)
        else:
            if has_cheap_grains:
                add_pts('Contém cereais baratos (trigo/milho)', -75)
            elif has_quality_grains and not has_cheap_grains:
                add_pts('Cereais integrais de melhor digestibilidade', -24)
            else:
                add_pts('Contém cereais', -45)
            if is_fractionated:
                add_pts('Amidos/proteínas vegetais fracionadas', -42)

        # Detrimental additives
        if has_corn_gluten:
            add_pts('Glúten/proteína de milho', -60)
        if has_colorants:
            add_pts('Corantes artificiais', -75)
        if has_sugar:
            add_pts('Açúcares adicionados', -75)
        if has_artificial_preservatives:
            add_pts('Conservantes artificiais (BHA/BHT)', -45)

        # Functional Additives
        if has_taurine:
            add_pts('Taurina declarada', 9)
        if has_marine_omega:
            add_pts('Ómega-3 marinho (EPA/DHA/óleo peixe)', 9)
        if is_sterilised and has_urinary_support:
            add_pts('Suporte urinário (esterilizados)', 9)

        # 3. Macronutrients scoring (calibrated to Yuki's low-fat / balanced target profile)
        prot = nutri.get('protein', {}).get('value')
        if prot is not None:
            if prot >= 40.0:
                add_pts(f'Proteína excelente ({prot}%)', 36)
            elif prot >= 36.0:
                add_pts(f'Proteína ideal ({prot}%)', 21)
            elif prot >= 33.0:
                add_pts(f'Proteína moderada (<36%: {prot}%)', -18)
            elif prot >= 28.0:
                add_pts(f'Proteína baixa ({prot}%)', -45)
            else:
                add_pts(f'Proteína muito baixa ({prot}%)', -75)

        fat = nutri.get('fat', {}).get('value')
        if fat is not None:
            if 11.0 <= fat <= 13.0:
                add_pts(f'Gordura baixa/ideal ({fat}%)', 18)
            elif 9.0 <= fat < 11.0:
                add_pts(f'Gordura moderada-baixa ({fat}%)', 3)
            elif 13.0 < fat <= 15.0:
                add_pts(f'Gordura acima do ideal (>13%: {fat}%)', -18)
            elif 15.0 < fat <= 18.5:
                add_pts(f'Gordura elevada ({fat}%)', -42)
            else:
                add_pts(f'Gordura fora do limite seguro ({fat}%)', -66)

        if carbs is not None:
            if carbs <= 25.0:
                add_pts(f'Hidratos baixos ({carbs}%)', 36)
            elif carbs <= 32.0:
                add_pts(f'Hidratos equilibrados ({carbs}%)', 12)
            elif carbs <= 35.0:
                add_pts(f'Hidratos moderados-altos (>32%: {carbs}%)', -36)
            else:
                add_pts(f'Excesso de amido/hidratos (>35%: {carbs}%)', -72)

        fib = nutri.get('fiber', {}).get('value')
        if fib is not None:
            if 2.5 <= fib <= 4.5:
                add_pts(f'Fibra ideal ({fib}%)', 6)
            elif fib > 6.0:
                add_pts(f'Fibra excessiva ({fib}%)', -12)

        ash = nutri.get('ash', {}).get('value')
        if ash is not None:
            if 6.5 <= ash <= 8.5:
                add_pts(f'Cinza mineral equilibrada ({ash}%)', 6)
            elif ash > 9.5:
                add_pts(f'Cinza mineral elevada ({ash}%)', -12)

        # 4. Mineral balance
        mg = nutri.get('magnesium', {}).get('value')
        if mg is not None:
            if is_sterilised:
                if mg <= 0.08:
                    add_pts(f'Magnésio baixo ({mg}%)', 15)
                elif mg <= 0.10:
                    add_pts(f'Magnésio moderado ({mg}%)', 6)
                else:
                    add_pts(f'Magnésio alto ({mg}%)', -24)
            else:
                if mg <= 0.10:
                    add_pts(f'Magnésio controlado ({mg}%)', 9)
                elif mg > 0.12:
                    add_pts(f'Magnésio alto ({mg}%)', -15)

        ca_p = nutri.get('ca_p_ratio')
        if ca_p is not None:
            if 1.0 <= ca_p <= 1.5:
                add_pts(f'Rácio Ca:P ideal ({ca_p})', 12)
            elif ca_p > 1.8 or ca_p < 0.9:
                add_pts(f'Rácio Ca:P desequilibrado ({ca_p})', -18)

        phos = nutri.get('phosphorus', {}).get('value')
        if phos is not None and phos > 1.3 and not is_kitten:
            add_pts(f'Fósforo elevado ({phos}%)', -24)

        # 5. Formula complexity deduction (uncapped, zero-based)
        if complexity_penalty > 0:
            add_pts(f'Complexidade ({comp_count} ingr., {species_count} esp.)', -complexity_penalty)

        tier = 'Classificado'

        if pkg and pkg > 0:
            val_ratio = round(score / pkg, 2)
    else:
        tier = 'Não classificado (Dados insuficientes)'

    p['score'] = score
    p['tier'] = tier
    p['is_kitten'] = is_kitten
    p['is_sterilised'] = is_sterilised
    p['is_ranked'] = is_ready
    p['unranked_reasons'] = unranked_reasons
    p['first_ingredient'] = first_ingr
    p['meat_pct'] = meat_pct
    p['is_grain_free'] = is_grain_free
    p['has_grains'] = has_grains
    p['is_fractionated'] = is_fractionated
    p['has_corn_gluten'] = has_corn_gluten
    p['has_colorants'] = has_colorants
    p['has_sugar'] = has_sugar
    p['has_taurine'] = has_taurine
    p['has_marine_omega'] = has_marine_omega
    p['has_organs'] = has_organs
    p['composition_ingredient_count'] = comp_count
    p['animal_species_count'] = species_count
    p['is_extreme_complexity'] = is_extreme_complexity
    p['is_simple_formula'] = is_simple_formula
    p['score_breakdown'] = score_breakdown
    p['value_ratio'] = val_ratio
    p['carb_band'] = cb
    p['protein'] = nutri.get('protein', {}).get('value')
    p['fat'] = nutri.get('fat', {}).get('value')
    p['fiber'] = nutri.get('fiber', {}).get('value')
    p['ash'] = nutri.get('ash', {}).get('value')
    p['carbs'] = carbs

    retailer = p.get('retailer', 'Continente')
    p['retailer'] = retailer

    minified = {
        'id': p.get('pid'),
        'n': name,
        'b': brand,
        'p': p.get('price'),
        'pkg': pkg,
        'fi': first_ingr,
        'fresh': first_is_fresh_animal,
        'meat_pct': meat_pct,
        'k': is_kitten,
        'st': is_sterilised,
        't': tier,
        's': score,
        'vr': val_ratio,
        'ir': is_ready,
        'ur': unranked_reasons,
        'gf': is_grain_free,
        'grn': has_grains,
        'sug': has_sugar,
        'fr': is_fractionated,
        'cg': has_corn_gluten,
        'col': has_colorants,
        'tau': has_taurine,
        'omg': has_marine_omega,
        'org': has_organs,
        'prot': nutri.get('protein', {}).get('value'),
        'fat': nutri.get('fat', {}).get('value'),
        'fib': nutri.get('fiber', {}).get('value'),
        'ash': nutri.get('ash', {}).get('value'),
        'carb': carbs,
        'cb': cb,
        'simp': is_simple_formula,
        'ext': is_extreme_complexity,
        'comp_cnt': comp_count,
        'sp_cnt': species_count,
        'sb': score_breakdown,
        'u': p.get('pdp_url'),
        'r': retailer,
        'fid': p.get('formulation_id'),
        'rec': p.get('is_reconciled', False),
        'conf': p.get('has_material_conflict', False)
    }
    return p, minified
