import re
from .evidence import (
    normalize_nutrients,
    validate_composition,
    check_scoring_readiness,
    extract_first_ingredient,
    extract_total_meat_percentage,
    check_has_organs,
    split_multipack_recipes,
    extract_energy_kcal,
    FieldStatus,
)

# Specific animal protein species map (word boundaries prevent substring collisions).
# Used for per-recipe species count, monoproteic detection, and named-species first ingredient.
WET_SPECIES_MAP = {
    'chicken': [r'\bfrango\b', r'\bgalinha\b', r'\bchicken\b'],
    'turkey': [r'\bperu\b', r'\bperú\b', r'\bturkey\b'],
    'duck': [r'\bpato\b', r'\bduck\b'],
    'goose': [r'\bganso\b', r'\bgoose\b'],
    'beef': [r'\bvaca\b', r'\bbovino\b', r'\bbovina\b', r'\bvitela\b', r'\bbeef\b', r'\bveal\b'],
    'lamb': [r'\bborrego\b', r'\bcordeiro\b', r'\bovino\b', r'\blamb\b'],
    'pork': [r'\bporco\b', r'\bsu[íi]no\b', r'\bsu[íi]na\b', r'\bjavali\b', r'\bpresunto\b', r'\bpork\b', r'\bboar\b'],
    'rabbit': [r'\bcoelho\b', r'\blebre\b', r'\brabbit\b', r'\bhare\b'],
    'venison': [r'\bveado\b', r'\bcervo\b', r'\bcor[çc]o\b', r'\bgamo\b', r'\bvenison\b', r'\bdeer\b'],
    'goat': [r'\bcabrito\b', r'\bcabra\b', r'\bgoat\b'],
    'horse': [r'\bcavalo\b', r'\bhorse\b'],
    'kangaroo': [r'\bcanguru\b', r'\bkangaroo\b'],
    'buffalo': [r'\bb[úu]falo\b', r'\bbuffalo\b'],
    'quail': [r'\bcodorniz\b', r'\bquail\b'],
    'pheasant': [r'\bfais[ãa]o\b', r'\bpheasant\b'],
    'ostrich': [r'\bavestruz\b', r'\bostrich\b'],
    'salmon': [r'\bsalm[ãa]o\b', r'\bsalmon\b'],
    'herring': [r'\barenque\b', r'\bherring\b'],
    'mackerel': [r'\bcavala\b', r'\bsarda\b', r'\bmackerel\b'],
    'sardine': [r'\bsardinha\b', r'\bsardine\b'],
    'tuna': [r'\batum\b', r'\btuna\b'],
    'trout': [r'\btruta\b', r'\btrout\b'],
    'cod': [r'\bbacalhau\b', r'\bcod\b'],
    'hake': [r'\bpescada\b', r'\bhake\b'],
    'anchovy': [r'\banchova\b', r'\banchovy\b'],
    'pollock': [r'\bescamudo\b', r'\bpollock\b'],
    'seabream': [r'\bdourada\b'],
    'seabass': [r'\brobalo\b'],
    'shrimp': [r'\bcamar[ãa]o\b', r'\bshrimp\b', r'\bprawn\b'],
    'mussel': [r'\bmexilh[ãa]o\b', r'\bmussel\b'],
    'scallop': [r'\bvieira\b', r'\bscallop\b'],
    'squid': [r'\blula\b', r'\bsquid\b'],
    'octopus': [r'\bpolvo\b', r'\boctopus\b'],
    'crab': [r'\bcaranguejo\b', r'\bcrab\b'],
    'egg': [r'\bovos?\b', r'\beggs?\b'],
}

_PLANT_FIRST_TERMS = [
    'milho', 'trigo', 'cereais', 'arroz', 'ervilha', 'batata', 'farinha',
    'glúten', 'gluten', 'proteína vegetal', 'proteina vegetal', 'cevada',
    'subprodutos de origem vegetal', 'subprodutos vegetais', 'soja', 'aveia', 'legumes'
]

_ALLIUM_RE = re.compile(r'\b(?:alho-porro|alho\s+porro|alho|cebola|cebolinha|cebolinho)\b', re.I)

_RAW_CLAIM_RE = re.compile(r'\b(?:cru|crua|crus|cruas|raw)\b', re.I)
_PASTEURIZED_OR_COOKED_RE = re.compile(
    r'\b(?:pasteurizad[oa]s?|pasteuriza[çc][ãa]o|hpp|alta\s+press[ãa]o|high\s+pressure|esterilizad[oa]s?|cozid[oa]s?|cozinhad[oa]s?)\b',
    re.I
)

_SUGAR_TERMS = ['açúcar', 'açúcares', 'açucar', 'açucares', 'caramelo', 'xarope', 'dextrose', 'melaço']
_SUGAR_NEG_TERMS = [
    'sem açúcar', 'sem açucares', 'sem açúcares', 'sem acucar', 'não contém açúcar', 'não contém açúcares',
    'nao contem acucar', 'sem adição de açúcar', 'sem adição de açúcares', 'sem adicao de acucar', 'sem adicao de acucares',
    'sem açúcares adicionados', 'sem acucares adicionados', '0% açúcar', '0% açúcares', 'isento de açúcar', 'isento de açúcares'
]

_NEG_GRAIN_RE = re.compile(
    r'\b(?:0%|zero%?|sem|isento\s+de|não\s+contém|nao\s+contem|livre\s+de)\s+'
    r'(?:adição\s+de\s+|adicao\s+de\s+|de\s+)?'
    r'(?:cereais|grãos|graos|glúten|gluten|trigo|milho|arroz|aveia|soja)'
    r'(?:\s*(?:,|nem|ou|e)\s*(?:adição\s+de\s+|adicao\s+de\s+|de\s+)?(?:trigo|milho|arroz|aveia|soja|cereais|glúten|gluten|grãos|graos))*\b',
    re.I
)
_GRAIN_RE = re.compile(
    r'\b(?:cereais|trigo|milho|arroz|farinha\s+de\s+trigo|farinha\s+de\s+milho|aveia|cevada|centeio|sorgo)\b',
    re.I
)
_VEG_PROTEIN_RE = re.compile(
    r'\b(?:subprodutos\s+de\s+origem\s+vegetal|subprodutos\s+vegetais|'
    r'extra[ct]+os?\s+de\s+prote[íi]na(?:s)?\s+vegeta(?:l|is)|'
    r'concentrados?\s+de\s+prote[íi]na(?:s)?\s+vegeta(?:l|is))\b',
    re.I
)
_VAGUE_DERIVS_RE = re.compile(
    r'\b(?:carnes?|peixes?)\s+e\s+(?:subprodutos|derivados)|subprodutos\s+(?:animais|de\s+peixe)\b',
    re.I
)
_VAGUE_MULTI_SOURCE_RE = re.compile(
    r'\b(?:carnes?|peixes?|aves)\s+e\s+(?:subprodutos|derivados)|subprodutos\s+(?:animais|de\s+peixe|de\s+aves)|'
    r'v[áa]rios\s+peixes|peixes\s+do\s+oceano\b',
    re.I
)

# Extra gums (distinct from carrageenan and cassia gum)
_EXTRA_GUM_PATTERNS = {
    'goma_guar': re.compile(r'\b(?:goma\s+(?:de\s+)?guar|guar\s+gum|e412)\b', re.I),
    'goma_xantana': re.compile(r'\b(?:goma\s+(?:de\s+)?xantana|xanthan(?:\s+gum)?|e415)\b', re.I),
    'goma_alfarroba': re.compile(r'\b(?:goma\s+(?:de\s+)?(?:alfarroba|locusta|garrof[íi]n)|locust\s+bean\s+gum|carob\s+gum|e410)\b', re.I),
    'agar': re.compile(r'\b(?:agar[\s-]*agar|e406)\b', re.I),
    'alginato': re.compile(r'\b(?:alginato(?:\s+de\s+s[óo]dio)?|sodium\s+alginate|e401)\b', re.I),
    'goma_acacia': re.compile(r'\b(?:goma\s+(?:de\s+)?(?:ac[áa]cia|ar[áa]bica)|gum\s+arabic|e414)\b', re.I),
    'pectina': re.compile(r'\b(?:pectina|pectin|e440)\b', re.I),
    'cmc': re.compile(r'\b(?:carboximetilcelulose|e466)\b', re.I),
}

_CASSIA_RE = re.compile(r'\b(?:goma\s+(?:de\s+)?c[áa]ssia|cassia\s+gum|e499)\b', re.I)
_CARRAGEENAN_RE = re.compile(r'\b(?:carragenina|carragenano|carrageenan|e407)\b', re.I)
_CARRAGEENAN_NEG_RE = re.compile(r'\b(?:sem\s+carragenina|sem\s+carragenano|carrageenan[\s-]*free|isento\s+de\s+carragenina)\b', re.I)

# Starch thickeners (deduplicated so "amido de tapioca" counts once, not twice)
_STARCH_PATTERNS = [
    ('tapioca', re.compile(r'\b(?:(?:amido|f[ée]cula|mistura\s+de\s+amido)\s+(?:de\s+|\()?)?(?:tapioca|mandioca)\b', re.I)),
    ('amido', re.compile(r'\b(?:amido|starch)\b', re.I)),
    ('fecula', re.compile(r'\bf[ée]cula\b', re.I)),
]

# Digestive support
_PREBIOTIC_RE = re.compile(
    r'\b(?:inulin[ae]?|chic[óo]ria|chicory|fos|mos|'
    r'fruto[\s-]?oligossac[áa]ridos?|fructooligosaccharides?|'
    r'mano[\s-]?oligossac[áa]ridos?|mannan[\s-]?oligosaccharides?|'
    r'prebi[óo]tic[oa]s?)\b',
    re.I
)
_PROBIOTIC_ORG_RE = re.compile(
    r'\b(?:enterococcus\s+faecium|lactobacillus\b|bifidobacterium\b|'
    r'bacillus\s+subtilis|saccharomyces\s+boulardii|probi[óo]tic[oa]s?|probiotics?|4b1\d{3})\b',
    re.I
)
_ZOOTECHNICAL_RE = re.compile(r'\baditivos\s+zoot[ée]cnicos?\s*[:\-]\s*([^.;\n]+)', re.I)
_AMMONIUM_CHLORIDE_ONLY_RE = re.compile(r'\bcloreto\s+de\s+am[óo]nio\b|\bammonium\s+chloride\b', re.I)

# Urinary support
_URINARY_RE = re.compile(
    r'\b(?:dl[\s-]?metionina|dl[\s-]?methionine|metionina|methionine|'
    r'arando|cranberry|controlo\s+de\s+ph|ph\s+control)\b',
    re.I
)

# Marine omega-3
_OMEGA_WORD_RE = re.compile(r'\b(?:epa|dha)\b', re.I)
_OMEGA_TERMS = ['óleo de salmão', 'oleo de salmao', 'óleo de peixe', 'oleo de peixe', 'ómega-3', 'omega-3', 'salmon oil', 'fish oil']

# Life-stage keywords
_GROWTH_OR_ALL_STAGES_RE = re.compile(
    r'\b(?:j[úu]nior|junior|kitten|gatinhos?|filhotes?|crescimento|'
    r'todas\s+as\s+fases|all\s+life\s+stages|gesta[çc][ãa]o|lacta[çc][ãa]o)\b',
    re.I
)
_ADULT_ONLY_RE = re.compile(r'\b(?:adulto|adulta|adultos|adultas|adult)\b', re.I)
_KITTEN_AGE_MARKETING_RE = re.compile(
    r'\b(?:gatinhos?|kittens?|[2-9]\s*(?:a\s*\d+\s*)?meses|6[\s-]?7\s*meses)\b',
    re.I
)


def parse_wet_nutrition(nutri_text):
    return normalize_nutrients(nutri_text, category='wet')


def get_wet_carb_band(carbs_dmb):
    if carbs_dmb is None:
        return 'N/D'
    if carbs_dmb <= 10.0:
        return '<=10% DMB (Ideal)'
    elif carbs_dmb <= 15.0:
        return '10-15% DMB (Moderado)'
    else:
        return '>15% DMB (Elevado)'


def _count_recipe_species(recipe_text):
    """
    Counts distinct named animal protein species within a SINGLE recipe's composition block.
    Excludes pure extracted oils/fats and hydrolysate/digest palatants.
    """
    if not recipe_text:
        return 0, []
    protein_text = recipe_text.lower()
    # Exclude pure extracted oils/fats so chicken + 0.5% salmon oil stays monoproteic
    protein_text = re.sub(r'\b(?:[óo]leo|gordura|banha)\s+de\s+[a-záàâãéêíóôõúç]+', '', protein_text, flags=re.I)
    # Exclude flavour digests/hydrolysates
    protein_text = re.sub(r'\b(?:hidrolisad[oa]|digest)\s+de\s+[a-záàâãéêíóôõúç\s]+?(?=[,;.)]|$)', '', protein_text, flags=re.I)
    found = [
        species for species, patterns in WET_SPECIES_MAP.items()
        if any(re.search(pat, protein_text, re.I) for pat in patterns)
    ]
    return len(found), found


def _detect_starch_thickeners(recipe_lower):
    """Returns list of distinct starch thickeners found in a recipe (no double-count for 'amido de tapioca')."""
    cleaned = recipe_lower
    found = []
    # Match tapioca/mandioca first and strip the enclosing "amido/fécula de tapioca" phrase
    if _STARCH_PATTERNS[0][1].search(cleaned):
        found.append('tapioca')
        cleaned = _STARCH_PATTERNS[0][1].sub('', cleaned)
    if _STARCH_PATTERNS[1][1].search(cleaned):
        found.append('amido')
    if _STARCH_PATTERNS[2][1].search(cleaned):
        found.append('fecula')
    return found


def _detect_probiotics(text_to_check):
    """
    Detects declared probiotics (e.g. Enterococcus faecium, Lactobacillus, 4b1xxx codes,
    or zootechnical additives block when it is NOT solely ammonium chloride urinary acidifier).
    """
    if _PROBIOTIC_ORG_RE.search(text_to_check):
        return True
    for m in _ZOOTECHNICAL_RE.finditer(text_to_check):
        block = m.group(1).strip()
        # Exclude blocks whose only declared additive is ammonium chloride (urinary acidifier)
        if _AMMONIUM_CHLORIDE_ONLY_RE.search(block):
            stripped = _AMMONIUM_CHLORIDE_ONLY_RE.sub('', block)
            stripped = re.sub(r'[\d.,]+\s*(?:mg|g)?\s*(?:/\s*kg)?|\([^)]*\)|[\s,:/]', '', stripped, flags=re.I)
            if not stripped:
                continue
        if block:
            return True
    return False


def _evaluate_recipe(recipe_name, recipe_comp, additives_text, shared_meta):
    """
    Evaluates a single recipe composition block under Wet Food Scoring Rule Set v3.
    Never concatenates ingredient strings across varieties.
    """
    ingr_lower = recipe_comp.lower()
    additives_lower = (additives_text or '').lower()
    recipe_plus_add = f"{ingr_lower} {additives_lower}".strip()
    desc_lower = shared_meta['desc_lower']
    nutri_lower = shared_meta['nutri_lower']
    full_support_text = f"{recipe_plus_add} {desc_lower} {nutri_lower}"
    nutri = shared_meta['nutri']
    is_kitten = shared_meta['is_kitten']
    is_growth_or_all = shared_meta['is_growth_or_all']
    is_adult_at_kitten_age = shared_meta['is_adult_at_kitten_age']
    has_declared_energy = shared_meta['has_declared_energy']
    raw_flag_title = shared_meta['raw_flag_title']

    # First ingredient check
    first_ingr = extract_first_ingredient(recipe_comp)
    first_is_named_species = False
    first_is_plant = False
    if first_ingr:
        first_lower = first_ingr.lower()
        is_vague_first = bool(_VAGUE_DERIVS_RE.search(first_lower))
        if not is_vague_first:
            first_is_named_species = any(
                re.search(pat, first_lower, re.I)
                for patterns in WET_SPECIES_MAP.values()
                for pat in patterns
            )
        if not first_is_named_species and any(pl in first_lower for pl in _PLANT_FIRST_TERMS):
            first_is_plant = True

    # Meat content & token 4% trick (single recipe only)
    raw_meat_pct = extract_total_meat_percentage(recipe_comp)
    if raw_meat_pct == 4:
        is_token_4pct = True
        high_meat_pct = None
    else:
        is_token_4pct = False
        high_meat_pct = raw_meat_pct

    # Vague "carne e subprodutos" when meat <50% (suppressed at >=50%)
    has_vague_derivs = bool(_VAGUE_DERIVS_RE.search(ingr_lower))
    has_vague_byproducts = has_vague_derivs and (high_meat_pct is None or high_meat_pct < 50) and not is_token_4pct

    # Organ meats (single recipe only; excludes hydrolysate flavour digests)
    has_organs = check_has_organs(recipe_comp)

    # Species count & computed monoproteic (single recipe only; NEVER from claims!)
    species_count, species_list = _count_recipe_species(recipe_comp)
    has_vague_multi = bool(_VAGUE_MULTI_SOURCE_RE.search(ingr_lower))
    # Also disallow monoproteic when a generic multi-species umbrella (e.g. 'aves', 'peixes') appears
    # alongside a species from a different taxonomic group (e.g. '35% vaca, 35% aves')
    _poultry_set = {'chicken', 'turkey', 'duck', 'goose', 'quail', 'pheasant', 'ostrich', 'egg'}
    _fish_set = {'salmon', 'herring', 'mackerel', 'sardine', 'tuna', 'trout', 'cod', 'hake', 'anchovy', 'pollock', 'seabream', 'seabass', 'shrimp', 'mussel', 'scallop', 'squid', 'octopus', 'crab'}
    _no_broth_l = re.sub(r'\b(?:caldo|[óo]leo|gordura)\s+de\s+[a-záàâãéêíóôõúç]+', '', ingr_lower, flags=re.I)
    if species_count == 1:
        only_sp = species_list[0]
        if re.search(r'\baves\b', _no_broth_l) and only_sp not in _poultry_set:
            has_vague_multi = True
        elif re.search(r'\bpeixes?\b', _no_broth_l) and only_sp not in _fish_set:
            has_vague_multi = True
    is_monoproteic = (species_count == 1) and not has_vague_multi

    # Sugared gravy/jelly
    clean_sugar_text = re.sub(r'\b(?:fibra\s+de\s+)?cana-de-a[çc][úu]car\b', '', ingr_lower, flags=re.I)
    has_sugar = any(s in clean_sugar_text for s in _SUGAR_TERMS)
    if has_sugar and any(neg in clean_sugar_text for neg in _SUGAR_NEG_TERMS):
        has_sugar = False

    # Starch thickeners
    starch_thickeners = _detect_starch_thickeners(ingr_lower)

    # Thickeners (presence-check across recipe + additives)
    has_carrageenan = bool(_CARRAGEENAN_RE.search(recipe_plus_add))
    if has_carrageenan and _CARRAGEENAN_NEG_RE.search(recipe_plus_add):
        has_carrageenan = False
    has_cassia_gum = bool(_CASSIA_RE.search(recipe_plus_add))
    extra_gums = [gname for gname, gpat in _EXTRA_GUM_PATTERNS.items() if gpat.search(recipe_plus_add)]
    is_gum_free = (not has_carrageenan) and (not has_cassia_gum) and (len(extra_gums) == 0)

    # Plant protein & grains
    clean_grain_text = _NEG_GRAIN_RE.sub('', ingr_lower)
    has_grains = bool(_GRAIN_RE.search(clean_grain_text))
    has_veg_protein = bool(_VEG_PROTEIN_RE.search(ingr_lower))

    # Digestive support (checked in additives block too!)
    has_taurine = any(t in full_support_text for t in ['taurina', 'taurine'])
    has_marine_omega = bool(_OMEGA_WORD_RE.search(full_support_text)) or any(o in full_support_text for o in _OMEGA_TERMS)
    has_prebiotics = bool(_PREBIOTIC_RE.search(full_support_text))
    has_probiotics = _detect_probiotics(full_support_text)

    # Safety checks (new in v3)
    has_allium = bool(_ALLIUM_RE.search(ingr_lower))
    has_raw_flag = (raw_flag_title or bool(_RAW_CLAIM_RE.search(f"{shared_meta['name_lower']} {desc_lower}"))) and not bool(
        _PASTEURIZED_OR_COOKED_RE.search(f"{shared_meta['name_lower']} {desc_lower} {ingr_lower}")
    )
    has_urinary_support = bool(_URINARY_RE.search(full_support_text))

    # Zero-based v3 scoring
    score = 0
    breakdown = [['Base inicial', 0]]

    def add_pts(label, pts):
        nonlocal score
        if pts != 0:
            score += pts
            breakdown.append([label, pts])

    # 1. Meat content
    if high_meat_pct is not None:
        if high_meat_pct >= 70:
            add_pts(f'Teor de carne ≥70% ({high_meat_pct}%)', 60)
        elif high_meat_pct >= 50:
            add_pts(f'Teor de carne 50-70% ({high_meat_pct}%)', 40)
        elif high_meat_pct >= 30:
            add_pts(f'Teor de carne 30-50% ({high_meat_pct}%)', 20)

    if is_token_4pct:
        add_pts('Truque de rotulagem 4%', -84)
    elif has_vague_byproducts:
        add_pts('Subprodutos animais vagos (<50% carne)', -45)

    if first_is_plant:
        add_pts('1º ingrediente: origem vegetal', -75)

    if has_organs:
        add_pts('Contém miudezas nobres', 15)

    # 2. Species transparency
    if first_is_named_species:
        add_pts('1º ingrediente: espécie nomeada', 15)
    if is_monoproteic:
        add_pts('Monoproteico (≤1 espécie na receita)', 18)
    if species_count >= 4:
        add_pts(f'Múltiplas espécies na receita ({species_count})', -18)
    elif species_count >= 3:
        add_pts(f'Várias espécies na receita ({species_count})', -9)

    # 3. Moisture & format
    moisture_val = nutri.get('moisture', {}).get('value')
    if moisture_val is not None:
        if moisture_val >= 80.0:
            add_pts(f'Humidade ≥80% ({moisture_val}%)', 12)
        elif moisture_val >= 75.0:
            add_pts(f'Humidade 75-80% ({moisture_val}%)', 6)

    if has_sugar:
        add_pts('Açúcares adicionados (molho/gelatina)', -75)
    if starch_thickeners:
        add_pts(f'Espessantes de amido ({", ".join(starch_thickeners)})', -6 * len(starch_thickeners))

    # 4. Thickeners (presence-check)
    if has_carrageenan:
        add_pts('Contém carragenina', -24)
    if has_cassia_gum:
        add_pts('Contém goma de cássia', -12)
    if extra_gums:
        add_pts(f'Gomas adicionais ({len(extra_gums)})', -6 * len(extra_gums))
    if is_gum_free:
        add_pts('Sem gomas/espessantes', 9)

    # 5. Plant protein & grains
    if has_veg_protein:
        add_pts('Extratos de proteína vegetal', -45)
    if has_grains:
        if high_meat_pct is not None and high_meat_pct >= 60:
            add_pts('Contém cereais (carne ≥60%)', -12)
        else:
            add_pts('Contém cereais', -24)

    # 6. Macronutrients (DMB)
    prot_dmb = nutri.get('protein_dmb')
    if prot_dmb is not None:
        if is_kitten:
            if prot_dmb >= 45.0:
                add_pts(f'Proteína DMB ideal gatinho ({prot_dmb}%)', 36)
            elif prot_dmb < 35.0:
                add_pts(f'Proteína DMB baixa ({prot_dmb}%)', -45)
        else:
            if prot_dmb >= 50.0:
                add_pts(f'Proteína DMB excelente ({prot_dmb}%)', 36)
            elif prot_dmb >= 45.0:
                add_pts(f'Proteína DMB boa ({prot_dmb}%)', 15)
            elif prot_dmb < 35.0:
                add_pts(f'Proteína DMB baixa ({prot_dmb}%)', -45)

    fat_dmb = nutri.get('fat_dmb')
    if fat_dmb is not None:
        if 15.0 <= fat_dmb <= 25.0:
            add_pts(f'Gordura DMB ideal ({fat_dmb}%)', 15)
        elif fat_dmb < 12.0:
            add_pts(f'Gordura DMB baixa ({fat_dmb}%)', -12)
        elif fat_dmb > 35.0:
            if not is_kitten:
                add_pts(f'Gordura DMB muito elevada ({fat_dmb}%)', -24)
        elif fat_dmb > 30.0:
            add_pts(f'Gordura DMB elevada ({fat_dmb}%)', -12)

    carbs_dmb = nutri.get('carbs_dmb')
    if carbs_dmb is not None:
        if carbs_dmb <= 10.0:
            add_pts(f'Hidratos DMB ideais ({carbs_dmb}%)', 30)
        elif carbs_dmb <= 15.0:
            add_pts(f'Hidratos DMB moderados ({carbs_dmb}%)', 9)
        else:
            add_pts(f'Hidratos DMB elevados ({carbs_dmb}%)', -24)

    # 7. Digestive support
    if has_taurine:
        add_pts('Taurina declarada', 12)
    if has_marine_omega:
        add_pts('Ómega-3 marinho (EPA/DHA/salmão)', 12)
    if has_prebiotics:
        add_pts('Prebióticos (inulina/chicória/FOS/MOS)', 9)
    if has_probiotics:
        add_pts('Probióticos declarados', 6)

    # 8. Minerals
    phos_dmb = nutri.get('phosphorus_dmb')
    if phos_dmb is not None:
        if phos_dmb <= 1.2:
            add_pts(f'Fósforo DMB controlado ({phos_dmb}%)', 6)
        elif phos_dmb > 1.3 and not is_kitten:
            add_pts(f'Fósforo DMB elevado ({phos_dmb}%)', -24)

    ca_p = nutri.get('ca_p_ratio')
    if ca_p is not None:
        if 1.0 <= ca_p <= 1.5:
            add_pts(f'Rácio Ca:P ideal ({ca_p})', 12)
        elif ca_p < 0.9 or ca_p > 1.8:
            add_pts(f'Rácio Ca:P desequilibrado ({ca_p})', -18)

    mg_dmb = nutri.get('magnesium_dmb')
    if mg_dmb is not None:
        if mg_dmb <= 0.1:
            add_pts(f'Magnésio DMB ideal ({mg_dmb}%)', 6)
        elif mg_dmb > 0.12:
            add_pts(f'Magnésio DMB elevado ({mg_dmb}%)', -15)

    ca_dmb = nutri.get('calcium_dmb')
    if is_kitten and ca_dmb is not None:
        if ca_dmb < 0.8:
            add_pts(f'Cálcio DMB baixo p/ gatinho ({ca_dmb}%)', -9)
        elif 0.8 <= ca_dmb <= 1.8:
            add_pts(f'Cálcio DMB adequado p/ gatinho ({ca_dmb}%)', 3)

    # 9. Life-stage & energy
    if is_growth_or_all:
        add_pts('Completo p/ crescimento / todas as fases', 6)
    elif is_adult_at_kitten_age:
        add_pts('Adulto comercializado p/ idade de gatinho', -9)

    if has_declared_energy:
        add_pts('Energia declarada (kcal/100g)', 3)

    # 10. Safety
    if has_raw_flag:
        add_pts('Alerta: cru sem pasteurização/HPP', -12)
    if has_urinary_support:
        add_pts('Suporte urinário (DL-metionina/arando/pH)', 9)

    return {
        'name': recipe_name,
        'score': score,
        'score_breakdown': breakdown,
        'first_ingredient': first_ingr,
        'high_meat_pct': high_meat_pct,
        'is_token_4pct': is_token_4pct,
        'has_vague_byproducts': has_vague_byproducts,
        'has_organs': has_organs,
        'species_count': species_count,
        'species_list': species_list,
        'is_monoproteic': is_monoproteic,
        'has_sugar': has_sugar,
        'starch_thickeners': starch_thickeners,
        'has_carrageenan': has_carrageenan,
        'has_cassia_gum': has_cassia_gum,
        'extra_gums': extra_gums,
        'is_gum_free': is_gum_free,
        'has_grains': has_grains,
        'has_veg_protein': has_veg_protein,
        'has_taurine': has_taurine,
        'has_marine_omega': has_marine_omega,
        'has_prebiotics': has_prebiotics,
        'has_probiotics': has_probiotics,
        'has_allium': has_allium,
        'has_raw_flag': has_raw_flag,
        'has_urinary_support': has_urinary_support,
    }


def score_wet_product(p):
    name = p.get('name') or ''
    brand = p.get('brand') or ''
    desc = p.get('description') or ''
    ingr = p.get('ingredients') or ''
    nutri_raw = p.get('nutrition_raw') or ''

    text_to_check = f"{name} {desc} {ingr} {nutri_raw}".lower()
    title_desc = f"{name} {desc}".lower()
    brand_lower = brand.lower()
    name_lower = name.lower()
    desc_lower = desc.lower()

    # 0. Non-food items mistakenly crawled into food categories
    non_food_markers = [
        'arranhador', 'tapete para', 'comedouro', 'bebedouro', 'brinquedo',
        'tampa para lata', 'areia para', 'toalhete', 'escova', 'coleira'
    ]
    if any(k in name_lower for k in non_food_markers):
        return None, None

    # 1. Classification: Complete vs Complementary
    is_complementary = False
    title_comp_pattern = r'\b(?:sopa|soup|caldo|broth|hydra\s+care|shinycat|suplemento|iogurte|leite\s+para\s+gato|cat\s+milk|fillets|filetes|snack|petisco|treat)\b'
    general_comp_keywords = ['complementar', 'alimento complementar', 'complemento alimentar']

    is_complete_declared = bool(re.search(
        r'\b(?:(?:alimento|alimenta[çc][ãa]o|refei[çc][ãa]o|nutri[çc][ãa]o|dieta)\s+(?:\w+\s+){0,2}complet[oa]|100%\s*complete?|complete\s+(?:\w+\s+){0,2}(?:pet\s+food|cat\s+food|food|diet))\b',
        text_to_check, re.I
    ))

    if any(k in text_to_check for k in general_comp_keywords) or re.search(title_comp_pattern, title_desc, re.I):
        if not is_complete_declared:
            is_complementary = True
    elif any(b in brand_lower for b in ['schesir', 'ciao', 'churu', 'applaws', 'fish4cats', 'inaba', 'thrive', 'encore', 'cosma']):
        if not is_complete_declared:
            is_complementary = True

    if is_complementary or p.get('classification') in ['Complementar', 'complementary']:
        return None, None

    classification = 'Completo'

    # Life stage flags
    is_growth_or_all = bool(_GROWTH_OR_ALL_STAGES_RE.search(title_desc))
    is_kitten = any(k in title_desc for k in ['júnior', 'junior', 'kitten', 'gatinho', 'filhote', 'crescimento'])
    is_adult_at_kitten_age = (not is_growth_or_all) and bool(_ADULT_ONLY_RE.search(name_lower)) and bool(_KITTEN_AGE_MARKETING_RE.search(desc_lower))

    # Declared energy (kcal/100g, FEDIAF-style)
    energy_kcal = extract_energy_kcal(f"{ingr} {nutri_raw} {desc}")
    has_declared_energy = energy_kcal is not None

    # 2. Composition Validation
    comp_eval = validate_composition(ingr)
    has_valid_composition = (comp_eval['status'] == FieldStatus.VALID)

    # 3. Parse Analytical Components using Evidence Contract
    nutri = normalize_nutrients(nutri_raw, category='wet')
    p['nutrition_parsed'] = nutri

    # 4. Check Scoring Readiness Gate
    temp_p = dict(p)
    temp_p['classification'] = 'complete'
    temp_p['nutrition_normalized'] = nutri
    is_ready, unranked_reasons = check_scoring_readiness(temp_p, category='wet')

    # Defaults for output fields
    first_ingr = None
    has_sugar = None
    has_grains = None
    has_veg_protein = None
    has_organs = None
    has_carrageenan = None
    has_cassia_gum = None
    extra_gums = []
    is_gum_free = None
    starch_thickeners = []
    has_taurine = any(t in text_to_check for t in ['taurina', 'taurine'])
    has_marine_omega = bool(_OMEGA_WORD_RE.search(text_to_check)) or any(o in text_to_check for o in _OMEGA_TERMS)
    has_prebiotics = bool(_PREBIOTIC_RE.search(text_to_check))
    has_probiotics = _detect_probiotics(text_to_check)
    has_allium = False
    has_raw_flag = False
    has_urinary_support = bool(_URINARY_RE.search(text_to_check))
    high_meat_pct = None
    species_count = None
    is_monoproteic = False
    is_multipack = False
    recipe_scores = []
    score_min = None
    score_max = None
    score_range = None

    score = None
    tier = 'Não classificado (Dados insuficientes)'
    val_ratio = None
    cb = get_wet_carb_band(nutri.get('carbs_dmb'))
    pkg = p.get('unit_price_kg')
    try:
        pkg = float(pkg) if pkg is not None else None
    except (ValueError, TypeError):
        pkg = None
    score_breakdown = []

    if has_valid_composition:
        recipes, additives_text = split_multipack_recipes(comp_eval['text'])
        is_multipack = len(recipes) >= 2
        shared_meta = {
            'name_lower': name_lower,
            'desc_lower': desc_lower,
            'nutri_lower': nutri_raw.lower(),
            'nutri': nutri,
            'is_kitten': is_kitten,
            'is_growth_or_all': is_growth_or_all,
            'is_adult_at_kitten_age': is_adult_at_kitten_age,
            'has_declared_energy': has_declared_energy,
            'raw_flag_title': bool(_RAW_CLAIM_RE.search(f"{name_lower} {desc_lower}")),
        }

        evals = [
            _evaluate_recipe(rname, rbody, additives_text, shared_meta)
            for rname, rbody in recipes
        ]

        # Safety veto: Allium in ANY recipe excludes the product from ranking
        has_allium = any(ev['has_allium'] for ev in evals)
        if has_allium:
            is_ready = False
            if 'allium_toxicity_veto' not in unranked_reasons:
                unranked_reasons.append('allium_toxicity_veto')

        # Choose the minimum-scoring recipe as the canonical pack score (conservative GI/kitten rule)
        worst_ev = min(evals, key=lambda e: e['score'])
        best_ev = max(evals, key=lambda e: e['score'])

        score_min = worst_ev['score']
        score_max = best_ev['score']
        score_range = f"{score_min}–{score_max}" if (is_multipack and score_min != score_max) else None

        recipe_scores = [
            {
                'name': ev['name'],
                'score': ev['score'],
                'meat_pct': ev['high_meat_pct'],
                'species_count': ev['species_count'],
                'is_monoproteic': ev['is_monoproteic'],
                'has_allium': ev['has_allium'],
                'score_breakdown': ev['score_breakdown'],
            }
            for ev in evals
        ]

        # Pack-level flags reflect the canonical (min-score) recipe, with conservative OR for hazard flags
        first_ingr = worst_ev['first_ingredient']
        high_meat_pct = worst_ev['high_meat_pct']
        species_count = worst_ev['species_count']
        is_monoproteic = all(ev['is_monoproteic'] for ev in evals)
        has_organs = worst_ev['has_organs']
        has_sugar = any(ev['has_sugar'] for ev in evals)
        has_grains = any(ev['has_grains'] for ev in evals)
        has_veg_protein = any(ev['has_veg_protein'] for ev in evals)
        has_carrageenan = any(ev['has_carrageenan'] for ev in evals)
        has_cassia_gum = any(ev['has_cassia_gum'] for ev in evals)
        extra_gums = sorted({g for ev in evals for g in ev['extra_gums']})
        is_gum_free = all(ev['is_gum_free'] for ev in evals)
        starch_thickeners = sorted({s for ev in evals for s in ev['starch_thickeners']})
        has_taurine = all(ev['has_taurine'] for ev in evals)
        has_marine_omega = worst_ev['has_marine_omega']
        has_prebiotics = worst_ev['has_prebiotics']
        has_probiotics = worst_ev['has_probiotics']
        has_raw_flag = any(ev['has_raw_flag'] for ev in evals)
        has_urinary_support = worst_ev['has_urinary_support']

        if is_ready:
            score = score_min
            score_breakdown = worst_ev['score_breakdown']
            tier = 'Classificado'
            if pkg and pkg > 0:
                val_ratio = round(score / pkg, 2)
        elif has_allium:
            tier = 'Excluído (Risco de Toxicidade — Allium)'
    else:
        if is_complementary:
            tier = 'Complementar (Excluído)'
        else:
            tier = 'Não classificado (Dados insuficientes)'

    p['score'] = score
    p['score_min'] = score_min if is_ready else None
    p['score_max'] = score_max if is_ready else None
    p['score_range'] = score_range if is_ready else None
    p['is_multipack'] = is_multipack
    p['recipe_count'] = len(recipe_scores) if recipe_scores else (1 if has_valid_composition else 0)
    p['recipe_scores'] = recipe_scores
    p['tier'] = tier
    p['classification'] = classification
    p['first_ingredient'] = first_ingr
    p['is_kitten'] = is_kitten
    p['is_growth_or_all_stages'] = is_growth_or_all
    p['is_ranked'] = is_ready
    p['unranked_reasons'] = unranked_reasons
    p['has_sugar'] = has_sugar
    p['has_grains'] = has_grains
    p['has_veg_protein'] = has_veg_protein
    p['has_organs'] = has_organs
    p['species_count'] = species_count
    p['is_monoproteic'] = is_monoproteic
    p['has_carrageenan'] = has_carrageenan
    p['has_cassia_gum'] = has_cassia_gum
    p['extra_gums'] = extra_gums
    p['is_gum_free'] = is_gum_free
    p['starch_thickeners'] = starch_thickeners
    p['has_taurine'] = has_taurine
    p['has_marine_omega'] = has_marine_omega
    p['has_prebiotics'] = has_prebiotics
    p['has_probiotics'] = has_probiotics
    p['has_allium'] = has_allium
    p['has_raw_flag'] = has_raw_flag
    p['has_urinary_support'] = has_urinary_support
    p['energy_kcal_100g'] = energy_kcal
    p['high_meat_pct'] = high_meat_pct
    p['score_breakdown'] = score_breakdown
    p['value_ratio'] = val_ratio
    p['carb_band'] = cb
    p['protein'] = nutri.get('protein', {}).get('value')
    p['fat'] = nutri.get('fat', {}).get('value')

    retailer = p.get('retailer', 'Continente')
    p['retailer'] = retailer

    minified = {
        'id': p.get('pid'),
        'n': name,
        'b': brand,
        'p': p.get('price'),
        'pkg': pkg,
        'c': classification,
        'fi': first_ingr,
        'k': is_kitten,
        't': tier,
        's': score,
        'smin': score_min if is_ready else None,
        'smax': score_max if is_ready else None,
        'mp': is_multipack,
        'rc': p['recipe_count'],
        'rs': [
            {'n': r['name'], 's': r['score'], 'm': r['meat_pct'], 'sp': r['species_count'], 'sb': r['score_breakdown']}
            for r in recipe_scores
        ] if is_multipack else [],
        'vr': val_ratio,
        'ir': is_ready,
        'ur': unranked_reasons,
        'sug': has_sugar,
        'grn': has_grains,
        'veg': has_veg_protein,
        'org': has_organs,
        'sp': species_count,
        'mono': is_monoproteic,
        'carr': has_carrageenan,
        'cass': has_cassia_gum,
        'gf_gum': is_gum_free,
        'tau': has_taurine,
        'omg': has_marine_omega,
        'pre': has_prebiotics,
        'pro': has_probiotics,
        'uri': has_urinary_support,
        'raw': has_raw_flag,
        'all': has_allium,
        'kcal': energy_kcal,
        'meat_pct': high_meat_pct,
        'prot': nutri.get('protein', {}).get('value'),
        'fat': nutri.get('fat', {}).get('value'),
        'carb': nutri.get('carbs_dmb'),
        'cb': cb,
        'sb': score_breakdown,
        'u': p.get('pdp_url'),
        'r': retailer,
        'fid': p.get('formulation_id'),
        'rec': p.get('is_reconciled', False),
        'conf': p.get('has_material_conflict', False),
    }
    return p, minified
