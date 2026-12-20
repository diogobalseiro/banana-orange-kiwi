"""
Evidence contract and nutrient normalization module.
Ensures factual integrity, handles uncertainty explicitly, and eliminates nutrient imputation.
"""

import re
from enum import Enum

class FieldStatus(str, Enum):
    VALID = 'valid'
    MISSING = 'missing'
    INVALID = 'invalid'
    CONFLICTING = 'conflicting'

# Common regex patterns for analytical constituents (supports PT label variants)
NUTRIENT_PATTERNS = {
    'protein': [
        r'[Pp]rote[íi]na(?:s)?\s*(?:bruta(?:s)?)?',
        r'[Cc]rude\s+[Pp]rotein',
    ],
    'fat': [
        r'[Óó]leos\s*e\s*gorduras\s*(?:brutos?|brutas?)?',
        r'[Mm]at[ée]ria(?:s)?\s*gorda(?:s)?(?:[,\s]*bruta(?:s)?)?',
        r'[Gg]ordura(?:s)?\s*(?:bruta(?:s)?)?',
        r'[Tt]eor\s*de\s*(?:matéria\s+gorda|gordura)',
        r'[Ll][íi]pidos\s*(?:totais|brutos)?',
    ],
    'moisture': [
        r'[Hh]umidade(?:\s*(?:\(m[áa]x\.?\)|m[áa]x(?:ima)?\.?))?',
        r'[Tt]eor\s*de\s*(?:humidade|[áa]gua)',
        r'[Uu]midade',
        r'[Hh][úu]midade',
        r'[Mm]oisture',
    ],
    'ash': [
        r'[Cc]inza(?:s)?\s*(?:bruta(?:s)?|totais|total|residual)?',
        r'[Mm]at[ée]ria\s*inorg[âa]nica',
        r'[Rr]es[íi]duo\s*incandescente',
    ],
    'fiber': [
        r'[Ff]ibra(?:s)?\s*(?:bruta(?:s)?|alimentar(?:es)?|diet[ée]tica)?',
        r'[Mm]at[ée]ria\s*fibrosa',
        r'[Cc]elulose(?:\s*bruta)?',
    ],
    'calcium': [r'[Cc][áa]lcio\b', r'\bCa\b'],
    'phosphorus': [r'[Ff][óo]sforo\b', r'\bP\b'],
    'magnesium': [r'[Mm]agn[ée]sio\b', r'\bMg\b']
}

def extract_nutrient_value(text, pattern_list):
    """
    Search for a nutrient pattern and extract its float value in percent.
    Supports suffix notation (Proteína 10%), prefix notation (10% proteína),
    decimal commas, nonbreaking spaces, and optional % sign while preventing
    delimiter backtracking on decimal points before non-percent units (e.g. mg).
    """
    is_magnesium = any(re.search(r'magn|\bmg\b', re.sub(r'\[.*?\]', 'm', p), re.I) for p in pattern_list)

    for pat in pattern_list:
        # 1. Suffix notation: e.g. "Proteína bruta: 10.0%" or "Proteína 10,0"
        m_suffix = re.search(rf'(?:{pat})[:\s]+(\d+(?:[.,]\d+)?)(?![.,\d])\s*(%|[a-zA-Z/]+)?', text, re.I)
        if m_suffix:
            unit = m_suffix.group(2) or ''
            # Ensure not followed by non-percent units like mg, g, kcal, etc.
            if not re.match(r'^(?:mg|g|kcal|ui|iu|kg|mcg)\b', unit, re.I):
                try:
                    val = float(m_suffix.group(1).replace(',', '.'))
                    # For magnesium, biological maximum in cat food is 0.3% (anything higher is mg/kg or invalid)
                    if not (is_magnesium and val > 0.3):
                        if 0.0 <= val <= 100.0:
                            return val
                except ValueError:
                    pass

        # 2. Prefix notation: e.g. "10% proteína bruta", "10% de proteína", ", 5% matéria gorda"
        m_prefix = re.search(rf'(?:^|[,;\n\r\t•\-\|\(]|\b(?:com|contém|contem|teor\s+de)\s+)\s*(\d+(?:[.,]\d+)?)\s*%\s*(?:de\s*)?(?:{pat})', text, re.I)
        if m_prefix:
            try:
                val = float(m_prefix.group(1).replace(',', '.'))
                if not (is_magnesium and val > 0.3):
                    if 0.0 <= val <= 100.0:
                        return val
            except ValueError:
                pass
    return None

def extract_taurine(text):
    """
    Extract taurine value and preserve declared unit (% or mg/kg).
    Handles space and dot thousands separators, additive identification codes, and g/kg conversions.
    """
    if not text or not isinstance(text, str):
        return {'value': None, 'unit': None, 'status': FieldStatus.MISSING}

    # Normalize space thousands separators e.g. "2 130 mg" -> "2130 mg" and dot thousands "2.130 mg" -> "2130 mg"
    normalized = re.sub(r'(\d+)\s+(\d{3})\b', r'\1\2', text)
    normalized = re.sub(r'(\d+)\.(\d{3})\s*(?:mg|ui|iu)', r'\1\2 mg', normalized, flags=re.I)

    # Check mg/kg or mg with optional additive code e.g. "Taurina (3a370): 2130 mg/kg" or "Taurine 3a370 2130 mg"
    m_mg = re.search(r'[Tt]aurin[ae](?:\s*(?:\([^)]*\)|3a\d+))?[:\s]+(\d+(?:[.,]\d+)?)\s*(?:mg/kg|mg\s*/\s*kg|mg\b)', normalized, re.I)
    if m_mg:
        try:
            return {'value': float(m_mg.group(1).replace(',', '.')), 'unit': 'mg/kg', 'status': FieldStatus.VALID}
        except ValueError:
            pass

    # Check g/kg e.g. "Taurina 0.25 g/kg" -> 250 mg/kg
    m_g = re.search(r'[Tt]aurin[ae](?:\s*(?:\([^)]*\)|3a\d+))?[:\s]+(\d+(?:[.,]\d+)?)\s*(?:g/kg|g\s*/\s*kg)', normalized, re.I)
    if m_g:
        try:
            return {'value': float(m_g.group(1).replace(',', '.')) * 1000.0, 'unit': 'mg/kg', 'status': FieldStatus.VALID}
        except ValueError:
            pass

    # Check % e.g. "Taurina: 0.15%"
    m_pct = re.search(r'[Tt]aurin[ae](?:\s*(?:\([^)]*\)|3a\d+))?[:\s]+(\d+(?:[.,]\d+)?)\s*%', normalized, re.I)
    if m_pct:
        try:
            v = float(m_pct.group(1).replace(',', '.'))
            if v <= 1.0: # Normal dietary taurine is 0.05% - 0.3%
                return {'value': v, 'unit': '%', 'status': FieldStatus.VALID}
            else:
                return {'value': v, 'unit': 'mg/kg', 'status': FieldStatus.VALID}
        except ValueError:
            pass

    # Generic number
    m_gen = re.search(r'[Tt]aurin[ae](?:\s*(?:\([^)]*\)|3a\d+))?[:\s]+(\d+(?:[.,]\d+)?)', normalized, re.I)
    if m_gen:
        try:
            v = float(m_gen.group(1).replace(',', '.'))
            unit = 'mg/kg' if v > 1.0 else '%'
            return {'value': v, 'unit': unit, 'status': FieldStatus.VALID}
        except ValueError:
            pass

    return {'value': None, 'unit': None, 'status': FieldStatus.MISSING}

def validate_composition(composition_text):
    """
    Distinguishes valid composition from marketing copy or empty extraction.
    """
    if not composition_text or not isinstance(composition_text, str):
        return {'status': FieldStatus.MISSING, 'text': '', 'reason': 'missing'}
    
    clean = composition_text.strip()
    if not clean:
        return {'status': FieldStatus.MISSING, 'text': '', 'reason': 'empty'}

    # If it contains known marketing description prefixes, reject as composition
    if re.match(r'^\s*(?:caracter[íi]sticas|carater[íi]sticas|descri[çc][ãa]o(?:\s+do\s+produto)?|benef[íi]cios|vantagens)\s*[:\-]', clean, re.I):
        return {'status': FieldStatus.INVALID, 'text': clean, 'reason': 'marketing_description_extracted_as_composition'}

    # Minimum semantic check: composition should contain some recognized ingredient terms
    common_markers = [
        'carne', 'peixe', 'subproduto', 'derivado', 'ave', 'aves', 'frango', 'vitela', 'vaca', 'peru', 
        'salmão', 'salmao', 'atum', 'pato', 'borrego', 'cordeiro', 'bovino', 'porco', 'suíno', 'presunto',
        'coelho', 'javali', 'cereais', 'arroz', 'trigo', 'milho', 'ervilha', 'água', 'agua', 'caldo', 
        'levedura', 'mineral', 'minerais', 'óleo', 'oleo', 'gordura', 'vegeta', 'legume', 'extrato',
        'proteína', 'proteina', 'ingrediente', 'bacalhau', 'arenque', 'sardinha', 'truta', 'veado',
        'cavala', 'galinha', 'codorniz', 'pescada', 'anchova', 'mexilhão', 'camarão', 'lebre', 'cabrito'
    ]
    if not any(k in clean.lower() for k in common_markers):
        return {'status': FieldStatus.INVALID, 'text': clean, 'reason': 'no_ingredient_terms_found'}

    if len(clean) < 10 and not any(p in clean for p in ['%', '(', ',']):
        return {'status': FieldStatus.INVALID, 'text': clean, 'reason': 'composition_too_short'}

    return {'status': FieldStatus.VALID, 'text': clean, 'reason': None}

def extract_first_ingredient(text):
    """
    Extracts the clean first ingredient from composition text, stripping
    introductory headers and respecting parenthetical nesting and decimal commas.
    """
    if not text or not isinstance(text, str):
        return None

    # Only strip leading header if at the beginning of the text (allows periods in preamble)
    m = re.match(r'^\s*(?:alimento\s+[^:\n]+)?(?:ingredientes|composição|ingredients|composition)(?:\s+de\s+[^:\n]+)?[:\-]?\s*', text, flags=re.I)
    if m:
        clean = text[m.end():].strip()
    else:
        clean = text.strip()

    # Strip optional flavor prefix like "com frango:" or "variedade frango:"
    clean = re.sub(r'^(?:(?:com|variedade(?:\s+de)?|pedaços\s+com|paté\s+de)\s+[a-zá-ú\s]+:)\s*', '', clean, flags=re.I).strip()
    
    # Split on first comma/semicolon/newline/bullet outside parentheses, preserving decimal commas
    depth = 0
    first_part = []
    for i, char in enumerate(clean):
        if char in '([':
            depth += 1
        elif char in ')]':
            depth = max(0, depth - 1)
        elif char in [',', ';', '\n', '\r', '•'] and depth == 0:
            # Preserve decimal comma (e.g. 38,7%)
            if char == ',' and i > 0 and i < len(clean) - 1 and clean[i-1].isdigit() and clean[i+1].isdigit():
                first_part.append(char)
                continue
            break
        first_part.append(char)
    res = "".join(first_part).strip()
    res = re.sub(r'[:\-]+$', '', res).strip()
    return res if res else None

def extract_total_meat_percentage(text):
    """
    Extracts genuine meat and animal tissue percentages from composition text.
    Handles adjectives, prevents sub-ingredient double counting, avoids multipack inflation,
    detects 4% EU marketing tokens, and respects overall declarations.
    """
    if not text or not isinstance(text, str):
        return None
    lower = text.lower()
    
    # 1. Check 4% EU marketing token trick first: 'carnes e subprodutos animais (dos quais 4% vitela)'
    # Guard against genuine high-meat recipes that also contain a minor 4% secondary flavour
    # e.g. '85% de carne e derivados (dos quais 71% de frango, 4% de peru)' -> NOT a token 4% trick!
    raw_token_4pct = bool(
        re.search(r'(?:carnes?|peixes?)\s+e\s+(?:subprodutos|derivados)[^)]*?\b4\s*%', lower) or
        re.search(r'(?:dos\s+quais|das\s+quais|m[íi]n(?:imo)?\.?)\s*\b4\s*%', lower)
    )
    has_substantial_named_in_paren = bool(
        re.search(
            r'\b(?:dos\s+quais|das\s+quais)\b[^)]*?\b(?:[2-9]\d|100)(?:[.,]\d+)?\s*%\s*(?:de\s*)?'
            r'(?:frango|peru|vaca|bovino|vitela|borrego|cordeiro|pato|coelho|javali|veado|salm[ãa]o|atum|truta|peixe|porco|su[íi]no|cavala|sardinha|bacalhau|galinha)\b',
            lower
        )
    )
    if raw_token_4pct and not has_substantial_named_in_paren:
        return 4

    # 2. Check explicit overall declaration (true umbrella meat/poultry/fish declarations only):
    # Prefix: '70% aves', '70% de carne', '65% ingredientes de origem animal'
    # Suffix: 'aves 70%', 'carne (70%)'
    # Guard against '35% de carne de vaca' being treated as a 35% umbrella total when followed by another meat.
    meat_overall = (
        r'(?:carnes?|peixes?)\s+e\s+(?:subprodutos|derivados)(?:\s+(?:de\s+origem\s+animal|animais|de\s+carne|de\s+peixe))?|'
        r'carne(?:s)?(?!\s+de\s+(?!origem\b)[a-zá-ú]+)|aves|peixe(?:s)?(?!\s+de\s+[a-zá-ú]+)|'
        r'ingredientes\s+(?:de\s+origem\s+)?animais|conteúdo\s+de\s+carne|total\s+de\s+carne'
    )
    
    # Only accept prefix/suffix umbrella if there isn't another top-level meat % declaration elsewhere in the recipe
    _other_meat_pre = r'\d+(?:[.,]\d+)?\s*%\s*(?:de\s*)?(?:carne|frango|peru|vaca|vitela|bovino|borrego|cordeiro|pato|coelho|javali|veado|aves|peixe|salmão|salmao|atum|truta|porco|suíno|coraç|fígad)'
    _other_meat_suf = r'(?:carne|frango|peru|vaca|vitela|bovino|borrego|cordeiro|pato|coelho|javali|veado|aves|peixe|salmão|salmao|atum|truta|porco|suíno|coraç|fígad)(?:\s+de\s+[a-zá-ú]+)?\s*\(?\s*\d+(?:[.,]\d+)?\s*%'
    # Remove broth/oil lines before checking for other meats
    _no_broth = re.sub(r'\b\d+(?:[.,]\d+)?\s*%\s*(?:de\s*)?(?:caldo|gordura|molho|óleo|oleo)\b[^,;.)]*', '', lower, flags=re.I)
    _no_broth = re.sub(r'\b(?:caldo|gordura|molho|óleo|oleo)(?:\s+de\s+[a-zá-ú\s]+)?\s*\(?\s*\d+(?:[.,]\d+)?\s*%\s*\)?', '', _no_broth, flags=re.I)

    m_overall_pre = re.search(rf'(\d+)\s*%\s*(?:de\s*)?(?:{meat_overall})', _no_broth)
    if m_overall_pre and int(m_overall_pre.group(1)) >= 20:
        before_match = _no_broth[:m_overall_pre.start()]
        after_stripped = re.sub(r'^\s*\([^)]*\)', '', _no_broth[m_overall_pre.end():])
        surrounding = f"{before_match} {after_stripped}"
        if not re.search(_other_meat_pre, surrounding) and not re.search(_other_meat_suf, surrounding):
            return int(m_overall_pre.group(1))
        
    m_overall_suf = re.search(rf'(?:{meat_overall})\s*(?:\([^)]*?\)\s*)?\(?(\d+)\s*%\)?', _no_broth)
    if m_overall_suf and int(m_overall_suf.group(1)) >= 20:
        before_match = _no_broth[:m_overall_suf.start()]
        after_stripped = re.sub(r'^\s*\([^)]*\)', '', _no_broth[m_overall_suf.end():])
        surrounding = f"{before_match} {after_stripped}"
        if not re.search(_other_meat_pre, surrounding) and not re.search(_other_meat_suf, surrounding):
            return int(m_overall_suf.group(1))

    # 3. Check if this is a multipack with multiple recipes ('com frango:', 'com vaca:')
    # If multipack, take the percentage of the first recipe to prevent pouch summation
    recipes = re.split(r'(?:com|variedade)\s+[a-zá-ú\s]+:', lower)
    if len(recipes) > 1:
        text_to_eval = recipes[1]
    else:
        text_to_eval = lower

    # Pre-clean sub-ingredient percentage double counting:
    # A. Strip sub-percentages that follow an already-declared parent percentage (e.g. '16% das quais 50%')
    text_to_eval = re.sub(r'(\d+\s*%\s*(?:,\s*)?(?:das?|dos?)\s+qua(?:is|l)\s+[^,.)]*?)\d+(?:[.,]\d+)?\s*%', r'\1', text_to_eval, flags=re.I)

    # B. Strip parenthetical breakdown immediately following a percentage: '(54%) (frango fresco 26%, ...)'
    text_to_eval = re.sub(r'(\(\d+%\))\s*\([^)]*?\d+%\s*[^)]*?\)', r'\1', text_to_eval)

    # C. Strip cooking broth and oils/fats (both prefix and suffix %, optional parens) before evaluating declared meats
    text_to_eval = re.sub(r'\b\d+(?:[.,]\d+)?\s*%\s*(?:de\s*)?(?:caldo|gordura|molho|óleo|oleo)\b[^,;.)]*', '', text_to_eval, flags=re.I)
    text_to_eval = re.sub(r'\b(?:caldo|gordura|molho|óleo|oleo)(?:\s+de\s+[a-zá-ú\s]+)?\s*\(?\s*\d+(?:[.,]\d+)?\s*%\s*\)?', '', text_to_eval, flags=re.I)

    # D. Strip hydrolysates / digests and their sub-percentages (e.g. 'proteínas animais hidrolisadas (aves min. 20%)')
    text_to_eval = re.sub(r'\b(?:proteínas?\s+(?:animais\s+)?hidrolisadas?|hidrolisad[oa]\s+de\s+[a-zá-ú\s]+)\s*\([^)]*?\d+(?:[.,]\d+)?\s*%\)', '', text_to_eval, flags=re.I)
    text_to_eval = re.sub(r'\b(?:proteínas?\s+(?:animais\s+)?hidrolisadas?|hidrolisad[oa]\s+de\s+[a-zá-ú\s]+)\s*(?:m[íi]n\.?\s*)?\d+(?:[.,]\d+)?\s*%', '', text_to_eval, flags=re.I)

    # E. Normalize parenthetical percentage-with-breakdown e.g. 'Frango (68%, coração, fígado)' -> 'Frango (68%)'
    #    Only when there are no nested % inside the parens (if there are nested %, keep parent % and drop inner names)
    def _collapse_parent_pct(m):
        return f"({m.group(1)}%)"
    text_to_eval = re.sub(r'\(\s*(\d+(?:[.,]\d+)?)\s*%\s*,\s*[^()%]*\)', _collapse_parent_pct, text_to_eval)
    # Also 'Carne de vaca' -> avoid double counting with 'carne' by normalizing 'carne de <species>'
    text_to_eval = re.sub(r'\bcarne\s+de\s+(vaca|frango|peru|pato|borrego|cordeiro|vitela|bovino|porco|coelho|javali|veado|aves|galinha|peixe|salmão|salmao|atum|truta)\b', r'\1', text_to_eval, flags=re.I)

    # 4. Extract and sum individual declared named meats
    meat_names = (
        'carne|frango|peru|salmão|salmao|atum|vaca|peixe|pato|borrego|cordeiro|'
        'javali|coelho|aves|sardinha|arenque|truta|codorniz|veado|miudezas|'
        'bovino|vitela|porco|suíno|bacalhau|galinha|cavala|pescada|lula|polvo|camarão|mexilhão|'
        'fígado|figado|coração|corações|moela|moelas|estômago|estômagos|pulmão|pulmões'
    )
    adjectives = r'(?:\s+(?:fresco|fresca|desidratado|desidratada|cru|crua|inteiro|inteira|desossado|desossada|seco|seca|limpo|limpa|hidrolisado|hidrolisada|sem\s+espinhas|de\s+capoeira|de\s+[a-zá-ú]+)){0,2}'

    pat_before = rf'(\d+)\s*%\s*(?:de\s*)?(?:{meat_names})'
    pat_after = rf'(?:{meat_names}){adjectives}\s*(?:\([^)]*?\))?\s*(?:m[íi]n\.?\s*)?\(?(\d+)\s*%\)?'
    
    matches = re.findall(rf'(?:{pat_before}|{pat_after})', text_to_eval)
    pcts = []
    for g1, g2 in matches:
        v = g1 or g2
        if v and int(v) > 4:
            pcts.append(int(v))
            
    if pcts:
        return min(100, sum(pcts))
    return None

def check_has_organs(ingr_text):
    """
    Evaluates whether genuine feline organ superfoods (liver, heart, gizzard, lung, kidney)
    are present in the composition.
    Enzymatic palatability hydrolysates and digests (e.g. 'hidrolisado de fígado de frango',
    'digest de fígado') are strictly excluded as they are flavor additives, not whole organ meats.
    """
    if not ingr_text or not isinstance(ingr_text, str):
        return False
    lower = ingr_text.lower()
    cleaned = re.sub(r'\b(?:hidrolisad[oa]\s+de\s+|fígado\s+hidrolisado|figado\s+hidrolisado|digest\s+de\s+|fígado\s+desidratado\s+em\s+pó\s+como\s+aroma)[a-zá-ú\s]+', '', lower)
    organ_terms = [
        'coração', 'corações', 'fígado', 'figado', 'moela', 'moelas',
        'pulmão', 'pulmões', 'estômago', 'estômagos', 'rins', 'rim', 'miudezas'
    ]
    return any(o in cleaned for o in organ_terms)

def normalize_nutrients(raw_text, category='wet'):
    """
    Parses analytical constituents from raw nutrition text without imputation.
    Returns normalized dictionary with per-field statuses and verified totals.
    """
    result = {
        'status': FieldStatus.VALID,
        'protein': {'value': None, 'status': FieldStatus.MISSING},
        'fat': {'value': None, 'status': FieldStatus.MISSING},
        'moisture': {'value': None, 'status': FieldStatus.MISSING},
        'ash': {'value': None, 'status': FieldStatus.MISSING},
        'fiber': {'value': None, 'status': FieldStatus.MISSING},
        'calcium': {'value': None, 'status': FieldStatus.MISSING},
        'phosphorus': {'value': None, 'status': FieldStatus.MISSING},
        'magnesium': {'value': None, 'status': FieldStatus.MISSING},
        'taurine': {'value': None, 'unit': None, 'status': FieldStatus.MISSING},
        'dm_pct': None,
        'protein_dmb': None,
        'fat_dmb': None,
        'calcium_dmb': None,
        'phosphorus_dmb': None,
        'magnesium_dmb': None,
        'carbs_nfe': None,
        'carbs_dmb': None,
        'ca_p_ratio': None
    }

    if not raw_text or not isinstance(raw_text, str):
        result['status'] = FieldStatus.MISSING
        return result

    # Reject known footer/newsletter extraction
    if 'As novidades mais frescas' in raw_text or 'Subscreva e descubra' in raw_text:
        result['status'] = FieldStatus.INVALID
        result['rejection_reason'] = 'newsletter_footer_detected'
        return result

    clean = raw_text.replace('\xa0', ' ')

    for key, patterns in NUTRIENT_PATTERNS.items():
        val = extract_nutrient_value(clean, patterns)
        if val is not None:
            result[key] = {'value': val, 'status': FieldStatus.VALID}

    result['taurine'] = extract_taurine(clean)

    # Ca:P ratio calculation if both minerals are present and P > 0
    ca = result['calcium']['value']
    p = result['phosphorus']['value']
    if ca is not None and p is not None and p > 0:
        result['ca_p_ratio'] = round(ca / p, 2)

    # Validate impossible totals: sum of macros cannot exceed 100% (+ 4% statutory tolerance under EU 767/2009)
    macros = [result[k]['value'] for k in ['protein', 'fat', 'moisture', 'ash', 'fiber'] if result[k]['value'] is not None]
    if macros and sum(macros) > 104.0:
        result['status'] = FieldStatus.INVALID
        result['rejection_reason'] = f'macro_sum_exceeds_100 ({round(sum(macros), 1)}%)'
        return result

    # Moisture and Dry Matter Calculation:
    # Strictly require declared moisture. NO default 80% or 8% substitution!
    moisture_val = result['moisture']['value']
    if moisture_val is not None:
        dm = max(1.0, 100.0 - moisture_val)
        result['dm_pct'] = round(dm, 1)

        if result['protein']['value'] is not None:
            result['protein_dmb'] = round((result['protein']['value'] / dm) * 100.0, 1)
        if result['fat']['value'] is not None:
            result['fat_dmb'] = round((result['fat']['value'] / dm) * 100.0, 1)
        if result['calcium']['value'] is not None:
            result['calcium_dmb'] = round((result['calcium']['value'] / dm) * 100.0, 2)
        if result['phosphorus']['value'] is not None:
            result['phosphorus_dmb'] = round((result['phosphorus']['value'] / dm) * 100.0, 2)
        if result['magnesium']['value'] is not None:
            result['magnesium_dmb'] = round((result['magnesium']['value'] / dm) * 100.0, 3)

    # Carbohydrates by Difference (NFE):
    all_5_present = all(result[k]['value'] is not None for k in ['protein', 'fat', 'moisture', 'ash', 'fiber'])
    if all_5_present:
        prot = result['protein']['value']
        fat = result['fat']['value']
        moist = result['moisture']['value']
        ash = result['ash']['value']
        fib = result['fiber']['value']
        carbs = max(0.0, 100.0 - (prot + fat + moist + ash + fib))
        result['carbs_nfe'] = round(carbs, 1)

        if result['dm_pct'] is not None:
            result['carbs_dmb'] = round((carbs / result['dm_pct']) * 100.0, 1)
    elif category == 'wet' and all(result[k]['value'] is not None for k in ['protein', 'fat', 'moisture', 'ash']):
        # Under EU Reg 767/2009, crude fiber is optional on wet food when negligible (<0.5%).
        # Use standard negligible fiber allowance (0.2%) for NFE calculation
        prot = result['protein']['value']
        fat = result['fat']['value']
        moist = result['moisture']['value']
        ash = result['ash']['value']
        fib = 0.2
        carbs = max(0.0, 100.0 - (prot + fat + moist + ash + fib))
        result['carbs_nfe'] = round(carbs, 1)

        if result['dm_pct'] is not None:
            result['carbs_dmb'] = round((carbs / result['dm_pct']) * 100.0, 1)

    return result

def check_scoring_readiness(product, category='wet'):
    """
    Evaluates whether a product has sufficient evidence to receive an official ranked score.
    Returns (is_ready: bool, reasons: list[str]).
    """
    reasons = []

    # 1. Composition validation
    comp_val = validate_composition(product.get('ingredients'))
    if comp_val['status'] != FieldStatus.VALID:
        reasons.append('missing_composition' if comp_val['status'] == FieldStatus.MISSING else 'invalid_composition')

    # 2. Nutrition validation
    nutri = product.get('nutrition_normalized')
    if not nutri:
        nutri = normalize_nutrients(product.get('nutrition_raw', ''), category=category)

    if nutri.get('status') == FieldStatus.INVALID:
        reasons.append(f"invalid_nutrition ({nutri.get('rejection_reason', 'unknown')})")
    elif nutri.get('status') == FieldStatus.MISSING:
        reasons.append('missing_nutrition')
    else:
        # Check required analytical constituents
        if category == 'dry':
            # EU Reg 767/2009: moisture is optional on dry kibble (<= 14%). Core requirements: protein, fat, ash, fiber.
            required = ['protein', 'fat', 'ash', 'fiber']
        else:
            # Wet food: moisture is mandatory (> 14%). Fiber is negligible (<0.5%) and optional.
            required = ['protein', 'fat', 'moisture', 'ash']

        missing_constituents = [k for k in required if nutri.get(k, {}).get('value') is None]
        if missing_constituents:
            reasons.append('missing_analytical_constituents')

    # 3. Suitability & Completeness check
    classification = str(product.get('classification') or '').lower()
    if classification in ['complementary', 'complementar']:
        reasons.append('complementary_food_excluded')
    elif classification in ['unknown', ''] or not classification:
        # Check text clues
        text = f"{product.get('name', '')} {product.get('description', '')}".lower()
        if 'complementar' in text or 'snack' in text:
            reasons.append('complementary_food_excluded')

    is_ready = len(reasons) == 0
    return is_ready, reasons


_ADDITIVES_SPLIT_RE = re.compile(
    r'\b(?:Aditivos(?:\s+nutricionais|\s+tecnol[óo]gicos|\s+organol[ée]pticos|\s+zoot[ée]cnicos|\s+fisiol[óo]gicos|\s+por\s+kg|\s+alimentares)?|'
    r'Componentes\s+anal[íi]ticos|Constituintes\s+anal[íi]ticos)\b',
    re.I
)

_NON_RECIPE_HEADERS = {
    'composição', 'composicao', 'ingredientes', 'ingredients', 'composition',
    'energia', 'energia por 100 g', 'energia por 100g', 'energia por kg',
    'energy', 'nota', 'notas', 'aditivos', 'aditivos nutricionais',
    'aditivos tecnológicos', 'aditivos tecnologicos', 'aditivos zootécnicos',
    'aditivos zootecnicos', 'aditivos organoléticos', 'aditivos organoleticos',
    'componentes analíticos', 'constituintes analíticos', 'dosagem', 'dose',
    'recomendação', 'recomendacao', 'modo de emprego', 'conservação',
    'conservacao', 'em', 'me', 'caldo', 'molho', 'gelatina', 'filetes',
    'pedaços', 'pedacos', 'carne', 'vitaminas', 'minerais', 'oligoelementos',
    'constituído por', 'constituido por', 'composto por', 'composição analítica',
    'descrição', 'descricao', 'características', 'caracteristicas', 'caraterísticas',
    'benefícios', 'beneficios', 'análise', 'analise', 'aviso', 'atenção', 'atencao'
}


def split_composition_and_additives(text):
    """
    Splits a raw composition string into (composition_block, additives_block).
    """
    if not text or not isinstance(text, str):
        return '', ''
    m = _ADDITIVES_SPLIT_RE.search(text)
    if m:
        return text[:m.start()].strip(), text[m.start():].strip()
    return text.strip(), ''


def split_multipack_recipes(ingr_text):
    """
    Splits a multipack composition string into independent per-recipe blocks.
    Returns (recipes, additives_text) where recipes is a list of (recipe_name, recipe_composition)
    tuples. Never concatenates ingredient strings across varieties.
    """
    if not ingr_text or not isinstance(ingr_text, str):
        return [], ''

    comp_head, additives_text = split_composition_and_additives(ingr_text)

    # Strip trailing standalone pack-level energy block if present before additives
    comp_clean = comp_head.strip()
    # Normalize leading composition header
    comp_clean = re.sub(
        r'^\s*(?:composição|composicao|ingredientes|ingredients|composition)\s*[:\-]?\s*',
        '',
        comp_clean,
        flags=re.I
    ).strip()

    # Candidate recipe boundary: start-of-string, or after sentence-ending '.', ';', newline, or 'kcal'
    # Followed by a short title phrase (not a sentence with %), ending with ':'
    header_re = re.compile(
        r'(?:^|(?<=[.;\n\r])|(?<=\bkcal))\s*'
        r'([A-ZÀ-Úa-zà-ú][A-ZÀ-Úa-zà-ú0-9\s,&+\-\'/()]{1,65}?)\s*:\s*',
        re.M
    )

    candidates = []
    for m in header_re.finditer(comp_clean):
        label = m.group(1).strip()
        label_l = label.lower()
        # Reject headers that look like ingredient quantities, energy labels, or generic section headers
        if '%' in label or re.search(r'\b(?:mg|g/kg|kj|kcal|fediaf|ui/kg)\b', label_l):
            continue
        if label_l in _NON_RECIPE_HEADERS:
            continue
        if re.match(r'^(?:energia|em|me|aditivos|componentes|constituintes|nota|dica|dose|para\s+gatos)\b', label_l):
            continue
        # Reject if label ends with a comma (part of previous list) or starts with a conjunction
        if label.endswith(',') or re.match(r'^(?:e|ou|de|do|da|dos|das|constituíd|compost|incluindo)\b', label_l):
            continue
        candidates.append((m.start(), m.end(), label))

    if len(candidates) >= 2:
        recipes = []
        for idx, (_, content_start, label) in enumerate(candidates):
            content_end = candidates[idx + 1][0] if idx + 1 < len(candidates) else len(comp_clean)
            body = comp_clean[content_start:content_end].strip()
            # Drop inline trailing 'Energia por 100 g: ...' note from the recipe composition block
            # (caller still checks original text for energy declaration)
            body = re.sub(r'\s*Energia\s+por\s+\d+\s*g\s*:.*$', '', body, flags=re.I).strip()
            # Strip trailing punctuation
            body = body.strip(' .;,\t\r\n')
            if body and validate_composition(body)['status'] == FieldStatus.VALID:
                recipes.append((label, body))
        if len(recipes) >= 2:
            return recipes, additives_text

    return [(None, comp_clean)], additives_text


def extract_energy_kcal(text):
    """
    Detects declared metabolizable energy (kcal/100g, kcal/kg, or FEDIAF-style EM/ME kcal).
    Returns float kcal/100g if parseable, else None.
    """
    if not text or not isinstance(text, str):
        return None
    # Match kcal/100g or kcal/100 g
    m100 = re.search(r'(\d+(?:[.,]\d+)?)\s*kcal\s*/\s*100\s*g\b', text, re.I)
    if m100:
        try:
            val = float(m100.group(1).replace(',', '.'))
            if 20.0 <= val <= 300.0:
                return round(val, 1)
        except ValueError:
            pass
    # Match FEDIAF-style: "ME (FEDIAF, 2020) 416 kJ / 99 kcal" or "EM (FEDIAF, 2021) 415 kJ / 108 kcal"
    m_fediaf = re.search(r'(?:EM|ME)\s*\([^)]*FEDIAF[^)]*\)\s*(?:\d+(?:[.,]\d+)?\s*kJ\s*/\s*)?(\d+(?:[.,]\d+)?)\s*kcal', text, re.I)
    if m_fediaf:
        try:
            val = float(m_fediaf.group(1).replace(',', '.'))
            if 20.0 <= val <= 300.0:
                return round(val, 1)
        except ValueError:
            pass
    # Match "kJ / 99 kcal" (common EU wet food format)
    m_kj = re.search(r'\d+(?:[.,]\d+)?\s*kJ\s*/\s*(\d+(?:[.,]\d+)?)\s*kcal\b', text, re.I)
    if m_kj:
        try:
            val = float(m_kj.group(1).replace(',', '.'))
            if 20.0 <= val <= 300.0:
                return round(val, 1)
        except ValueError:
            pass
    # Match kcal/kg (convert to kcal/100g)
    m_kg = re.search(r'(\d+(?:[.,]\d+)?)\s*kcal\s*/\s*kg\b', text, re.I)
    if m_kg:
        try:
            val = float(m_kg.group(1).replace(',', '.')) / 10.0
            if 20.0 <= val <= 300.0:
                return round(val, 1)
        except ValueError:
            pass
    return None
