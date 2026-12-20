import unittest
from src.scoring.wet_scorer import score_wet_product, get_wet_carb_band
from src.scoring.evidence import split_multipack_recipes, extract_energy_kcal, normalize_nutrients


def _base_product(**overrides):
    p = {
        'pid': 'test_v3',
        'name': 'Alimento Húmido Teste Frango',
        'brand': 'TestBrand',
        'price': 2.0,
        'unit_price_kg': 10.0,
        'description': 'Alimento completo para gatos adultos',
        'ingredients': 'Frango 70% (coração, fígado), caldo de frango 29%, minerais 1%',
        'nutrition_raw': 'Proteína bruta: 10.5%, Matéria gorda bruta: 4.5%, Humidade: 80.0%, Cinza bruta: 2.0%, Fibra bruta: 0.5%'
    }
    p.update(overrides)
    return p


def _breakdown_dict(full):
    return {label: pts for label, pts in full['score_breakdown']}


class TestWetScorerV3(unittest.TestCase):

    def test_carb_bands_v3(self):
        self.assertEqual(get_wet_carb_band(8.0), '<=10% DMB (Ideal)')
        self.assertEqual(get_wet_carb_band(10.0), '<=10% DMB (Ideal)')
        self.assertEqual(get_wet_carb_band(12.5), '10-15% DMB (Moderado)')
        self.assertEqual(get_wet_carb_band(15.0), '10-15% DMB (Moderado)')
        self.assertEqual(get_wet_carb_band(16.0), '>15% DMB (Elevado)')
        self.assertEqual(get_wet_carb_band(None), 'N/D')

    def test_meat_content_bands_and_token_4pct(self):
        full70, _ = score_wet_product(_base_product(ingredients='Frango 70%, caldo de frango 29%, minerais 1%'))
        full55, _ = score_wet_product(_base_product(ingredients='Frango 55%, caldo de frango 44%, minerais 1%'))
        full35, _ = score_wet_product(_base_product(ingredients='Frango 35%, caldo de frango 64%, minerais 1%'))
        full20, _ = score_wet_product(_base_product(ingredients='Frango 20%, caldo de frango 79%, minerais 1%'))
        self.assertEqual(_breakdown_dict(full70).get('Teor de carne ≥70% (70%)'), 60)
        self.assertEqual(_breakdown_dict(full55).get('Teor de carne 50-70% (55%)'), 40)
        self.assertEqual(_breakdown_dict(full35).get('Teor de carne 30-50% (35%)'), 20)
        self.assertFalse(any('Teor de carne' in k for k in _breakdown_dict(full20)))

        token, _ = score_wet_product(_base_product(
            ingredients='Carnes e subprodutos animais (dos quais 4% vaca), substâncias minerais'
        ))
        self.assertEqual(_breakdown_dict(token).get('Truque de rotulagem 4%'), -84)

        # Genuine 85% meat recipe with 71% chicken + 4% turkey must NOT trigger token 4% trick
        smaak, _ = score_wet_product(_base_product(
            ingredients='85% de carne e derivados de origem animal (dos quais 71% de frango, 4% de peru), 4% de cenoura, 2,7% de farinha de ervilha'
        ))
        self.assertEqual(smaak['high_meat_pct'], 85)
        self.assertNotIn('Truque de rotulagem 4%', _breakdown_dict(smaak))
        self.assertEqual(_breakdown_dict(smaak).get('Teor de carne ≥70% (85%)'), 60)

        # Beef + generic poultry ("aves") must NOT be scored as monoproteic
        beef_poultry, _ = score_wet_product(_base_product(
            ingredients='35% de carne de vaca, 35% de aves, 27,6% de caldo de carne, 1,5% de batatas, 0,7% de minerais'
        ))
        self.assertFalse(beef_poultry['is_monoproteic'])
        self.assertNotIn('Monoproteico (≤1 espécie na receita)', _breakdown_dict(beef_poultry))

    def test_vague_byproducts_suppressed_at_50pct(self):
        vague_low, _ = score_wet_product(_base_product(
            ingredients='Carnes e subprodutos animais (dos quais 8% vaca), minerais'
        ))
        vague_high, _ = score_wet_product(_base_product(
            ingredients='Carnes e subprodutos animais (55%), minerais'
        ))
        self.assertIn('Subprodutos animais vagos (<50% carne)', _breakdown_dict(vague_low))
        self.assertEqual(_breakdown_dict(vague_low)['Subprodutos animais vagos (<50% carne)'], -45)
        self.assertNotIn('Subprodutos animais vagos (<50% carne)', _breakdown_dict(vague_high))

    def test_monoproteic_computed_not_claimed_and_species_count(self):
        # Claims "monoproteico" in title, but actually contains 3 species (chicken + turkey + beef) -> NOT monoproteic, gets -9
        fake_mono, _ = score_wet_product(_base_product(
            name='Paté Monoproteico Gato',
            ingredients='Frango 40%, peru 20%, vaca 10%, caldo 29%, minerais 1%'
        ))
        self.assertFalse(fake_mono['is_monoproteic'])
        self.assertEqual(fake_mono['species_count'], 3)
        self.assertEqual(_breakdown_dict(fake_mono).get('Várias espécies na receita (3)'), -9)
        self.assertNotIn('Monoproteico (≤1 espécie na receita)', _breakdown_dict(fake_mono))

        # No claim, but truly 1 species (+ salmon oil excluded from species count) -> monoproteic +18
        true_mono, _ = score_wet_product(_base_product(
            name='Receita Simples',
            ingredients='Frango 70%, caldo de frango 28%, minerais 1%, óleo de salmão 1%'
        ))
        self.assertTrue(true_mono['is_monoproteic'])
        self.assertEqual(true_mono['species_count'], 1)
        self.assertEqual(_breakdown_dict(true_mono).get('Monoproteico (≤1 espécie na receita)'), 18)

        # 4 species -> -18 (not stacked with -9)
        four_sp, _ = score_wet_product(_base_product(
            ingredients='Frango 25%, peru 20%, vaca 15%, salmão 10%, caldo 29%, minerais 1%'
        ))
        self.assertEqual(four_sp['species_count'], 4)
        self.assertEqual(_breakdown_dict(four_sp).get('Múltiplas espécies na receita (4)'), -18)
        self.assertNotIn('Várias espécies na receita (4)', _breakdown_dict(four_sp))

    def test_thickeners_starches_and_gum_free(self):
        clean, _ = score_wet_product(_base_product())
        self.assertTrue(clean['is_gum_free'])
        self.assertEqual(_breakdown_dict(clean).get('Sem gomas/espessantes'), 9)

        gummy, _ = score_wet_product(_base_product(
            ingredients='Frango 70%, amido de tapioca, carragenina, goma de cássia, goma guar, goma xantana, minerais 1%'
        ))
        bd = _breakdown_dict(gummy)
        self.assertFalse(gummy['is_gum_free'])
        self.assertTrue(gummy['has_carrageenan'])
        self.assertTrue(gummy['has_cassia_gum'])
        self.assertEqual(bd.get('Contém carragenina'), -24)
        self.assertEqual(bd.get('Contém goma de cássia'), -12)
        self.assertEqual(bd.get('Gomas adicionais (2)'), -12)
        # "amido de tapioca" must count as 1 starch thickener, not 2
        self.assertEqual(bd.get('Espessantes de amido (tapioca)'), -6)
        self.assertNotIn('Sem gomas/espessantes', bd)

    def test_grains_reduced_penalty_at_60pct_meat(self):
        high_meat_grain, _ = score_wet_product(_base_product(
            ingredients='Frango 65%, arroz 5%, caldo de frango 29%, minerais 1%'
        ))
        low_meat_grain, _ = score_wet_product(_base_product(
            ingredients='Frango 40%, arroz 5%, caldo de frango 54%, minerais 1%'
        ))
        self.assertEqual(_breakdown_dict(high_meat_grain).get('Contém cereais (carne ≥60%)'), -12)
        self.assertEqual(_breakdown_dict(low_meat_grain).get('Contém cereais'), -24)

    def test_macros_dmb_kitten_vs_adult(self):
        # Kitten with protein DMB 48% (10.5% / 20% = 52.5%; try 9.6% / 20% = 48%) and fat DMB 37.5% (7.5% / 20%)
        kitten_p, _ = score_wet_product(_base_product(
            name='Comida Húmida Kitten Frango',
            description='Alimento completo para gatinhos em crescimento',
            nutrition_raw='Proteína: 9.6%, Gordura: 7.5%, Humidade: 80.0%, Cinza: 2.0%, Fibra: 0.4%'
        ))
        kbd = _breakdown_dict(kitten_p)
        self.assertEqual(kbd.get('Proteína DMB ideal gatinho (48.0%)'), 36)
        # Kitten exempt from top fat band (>35%)
        self.assertFalse(any('Gordura DMB muito elevada' in k for k in kbd))

        adult_p, _ = score_wet_product(_base_product(
            nutrition_raw='Proteína: 9.6%, Gordura: 7.5%, Humidade: 80.0%, Cinza: 2.0%, Fibra: 0.4%'
        ))
        abd = _breakdown_dict(adult_p)
        self.assertEqual(abd.get('Proteína DMB boa (48.0%)'), 15)
        self.assertEqual(abd.get('Gordura DMB muito elevada (37.5%)'), -24)

    def test_digestive_support_taurine_in_additives_prebiotics_and_probiotics(self):
        p, mini = score_wet_product(_base_product(
            ingredients='Frango 70%, caldo de frango 28%, inulina 0.1%, minerais 1%. Aditivos nutricionais: Taurina (3a370) 1500 mg/kg, Enterococcus faecium 10^9 UFC/kg, óleo de salmão 0.9%'
        ))
        bd = _breakdown_dict(p)
        self.assertTrue(p['has_taurine'])
        self.assertTrue(p['has_prebiotics'])
        self.assertTrue(p['has_probiotics'])
        self.assertTrue(p['has_marine_omega'])
        self.assertEqual(bd.get('Taurina declarada'), 12)
        self.assertEqual(bd.get('Ómega-3 marinho (EPA/DHA/salmão)'), 12)
        self.assertEqual(bd.get('Prebióticos (inulina/chicória/FOS/MOS)'), 9)
        self.assertEqual(bd.get('Probióticos declarados'), 6)

        # Ammonium chloride alone in "Aditivos zootécnicos" must NOT trigger probiotics bonus
        amm, _ = score_wet_product(_base_product(
            ingredients='Frango 70%, caldo de frango 29%, minerais 1%. Aditivos zootécnicos: Cloreto de amónio (1,1 g/kg).'
        ))
        self.assertFalse(amm['has_probiotics'])

    def test_minerals_dmb_and_kitten_calcium(self):
        nutri = normalize_nutrients(
            'Proteína: 10.5%, Gordura: 4.5%, Humidade: 80.0%, Cinza: 2.0%, Fibra: 0.5%, Cálcio: 0.28%, Fósforo: 0.22%, Magnésio: 0.018%',
            category='wet'
        )
        self.assertEqual(nutri['calcium_dmb'], 1.4)
        self.assertEqual(nutri['phosphorus_dmb'], 1.1)
        self.assertEqual(nutri['magnesium_dmb'], 0.09)
        self.assertEqual(nutri['ca_p_ratio'], 1.27)

        kitten_ok, _ = score_wet_product(_base_product(
            name='Comida Húmida Kitten Frango',
            nutrition_raw='Proteína: 10.5%, Gordura: 4.5%, Humidade: 80.0%, Cinza: 2.0%, Fibra: 0.5%, Cálcio: 0.28%, Fósforo: 0.22%, Magnésio: 0.018%'
        ))
        kbd = _breakdown_dict(kitten_ok)
        self.assertEqual(kbd.get('Fósforo DMB controlado (1.1%)'), 6)
        self.assertEqual(kbd.get('Rácio Ca:P ideal (1.27)'), 12)
        self.assertEqual(kbd.get('Magnésio DMB ideal (0.09%)'), 6)
        self.assertEqual(kbd.get('Cálcio DMB adequado p/ gatinho (1.4%)'), 3)

        kitten_low_ca, _ = score_wet_product(_base_product(
            name='Comida Húmida Kitten Frango',
            nutrition_raw='Proteína: 10.5%, Gordura: 4.5%, Humidade: 80.0%, Cinza: 2.0%, Fibra: 0.5%, Cálcio: 0.12%, Fósforo: 0.22%'
        ))
        self.assertEqual(_breakdown_dict(kitten_low_ca).get('Cálcio DMB baixo p/ gatinho (0.6%)'), -9)

    def test_life_stage_and_energy(self):
        self.assertEqual(extract_energy_kcal('EM (FEDIAF, 2021) 415 kJ / 108 kcal'), 108.0)
        self.assertEqual(extract_energy_kcal('90 kcal/100g'), 90.0)
        p, mini = score_wet_product(_base_product(
            name='Comida Húmida Gatinho Frango',
            description='Alimento completo para crescimento e todas as fases',
            ingredients='Frango 70%, caldo de frango 29%, minerais 1%. EM (FEDIAF, 2021) 415 kJ / 108 kcal'
        ))
        bd = _breakdown_dict(p)
        self.assertEqual(bd.get('Completo p/ crescimento / todas as fases'), 6)
        self.assertEqual(bd.get('Energia declarada (kcal/100g)'), 3)
        self.assertEqual(mini['kcal'], 108.0)

    def test_safety_allium_veto_raw_flag_and_urinary_support(self):
        allium, mini_a = score_wet_product(_base_product(
            ingredients='Frango 70%, caldo 28%, alho em pó 0.1%, minerais 1%'
        ))
        self.assertFalse(allium['is_ranked'])
        self.assertTrue(allium['has_allium'])
        self.assertIsNone(allium['score'])
        self.assertIn('allium_toxicity_veto', allium['unranked_reasons'])
        self.assertTrue(mini_a['all'])

        raw_p, _ = score_wet_product(_base_product(
            name='Dieta Raw Cru Frango para Gato',
            description='Alimento completo cru natural',
            ingredients='Frango 70%, caldo 29%, minerais 1%, DL-metionina 0.1%'
        ))
        bd = _breakdown_dict(raw_p)
        self.assertTrue(raw_p['has_raw_flag'])
        self.assertEqual(bd.get('Alerta: cru sem pasteurização/HPP'), -12)
        self.assertTrue(raw_p['has_urinary_support'])
        self.assertEqual(bd.get('Suporte urinário (DL-metionina/arando/pH)'), 9)

        # Pasteurized raw claim does NOT get -12
        hpp_p, _ = score_wet_product(_base_product(
            name='Dieta Raw Frango HPP',
            description='Alimento completo cru tratado por alta pressão HPP',
            ingredients='Frango 70%, caldo 29%, minerais 1%'
        ))
        self.assertFalse(hpp_p['has_raw_flag'])

    def test_multipack_scored_per_recipe_as_range_and_minimum(self):
        ingr = (
            'Frango puro: Frango (70%, coração, fígado), caldo de frango 29%, minerais 1%. '
            'Duo aves: Frango 35%, peru 20%, vaca 15%, caldo 29%, minerais 1%. '
            'Aditivos nutricionais: Taurina (3a370) 1500 mg/kg.'
        )
        recipes, add = split_multipack_recipes(ingr)
        self.assertEqual(len(recipes), 2)
        self.assertIn('Taurina', add)

        full, mini = score_wet_product(_base_product(
            name='Multipack Teste 6 x 200 g',
            ingredients=ingr
        ))
        self.assertTrue(full['is_multipack'])
        self.assertEqual(full['recipe_count'], 2)
        self.assertGreater(full['score_max'], full['score_min'])
        self.assertEqual(full['score'], full['score_min'])
        self.assertEqual(mini['smin'], full['score_min'])
        self.assertEqual(mini['smax'], full['score_max'])
        self.assertEqual(len(mini['rs']), 2)
        # First recipe is monoproteic (+18), second has 3 species (-9), never concatenated into 3 for both!
        self.assertTrue(full['recipe_scores'][0]['is_monoproteic'])
        self.assertEqual(full['recipe_scores'][0]['species_count'], 1)
        self.assertFalse(full['recipe_scores'][1]['is_monoproteic'])
        self.assertEqual(full['recipe_scores'][1]['species_count'], 3)

    def test_rejected_candidates_not_implemented(self):
        # Fish-first must receive NO penalty (rotation note is in UI instead)
        fish, _ = score_wet_product(_base_product(
            ingredients='Salmão 70%, caldo de salmão 29%, minerais 1%'
        ))
        chicken, _ = score_wet_product(_base_product(
            ingredients='Frango 70%, caldo de frango 29%, minerais 1%'
        ))
        self.assertEqual(fish['score'], chicken['score'])

        # Liver-heavy recipe must NOT be capped (organ transparency reward applies)
        liver, _ = score_wet_product(_base_product(
            ingredients='Frango 40%, fígado de frango 30%, caldo de frango 29%, minerais 1%'
        ))
        self.assertEqual(_breakdown_dict(liver).get('Contém miudezas nobres'), 15)


if __name__ == '__main__':
    unittest.main()
