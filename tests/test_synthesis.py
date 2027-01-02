"""Synthesis: the lights of a row and the window about a recipe, as recorded on 2026-12-26."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.i18n import use_language
from native.scaleform.reading import Reading
from native.scaleform.screens.synthesis import synthesis, window_title
from reader_calls import read
from scaleform_tree import Tree


class SynthesisTests(unittest.TestCase):
    RECIPE = ('Basic', 'No Modules Available', '0 reloads available', 'Nickel: 0 of 4', 'Carbon: 1 of 3', 'Sulphur: 0 of 2')

    def setUp(self):
        self.enterContext(use_language('en'))
        tree = self.tree = Tree()
        rows = [tree.part(None, [tree.text('label', name), tree.text('required', need), tree.text('current', have)],
                          'x::RecipeInfoItemRenderer')
                for name, need, have in (('Nickel', '4', '0'), ('Carbon', '3', '1'), ('Sulphur', '2', '0'))]
        recipe = tree.part('recipeInfo', [
            tree.text('buttonLabel', 'No Modules Available'), tree.text('availabilityLabel', '0 reloads available'),
            tree.text('bonusLabel', ''), tree.text(None, 'Micro Resource'), tree.text(None, 'Cost'), tree.text(None, 'Current'),
            tree.part('_list', [tree.part(None, [tree.part(None, rows)])])], 'x::RecipeInfo', _data={'id': 0})
        tabs = [tree.part(None, [tree.text('labelField', name)], 'x::PerksTab', _data={'id': number})
                for number, name in enumerate(('Basic', 'Standard', 'Premium'))]
        self.perks = tree.part(None, [recipe, tree.part('_tabList', [tree.part(None, tabs)])], 'x::Perks')
        info = tree.part(None, [tree.text('infoField', 'Materials make ammunition. Basic gives half of it.')], 'x::ModuleManagementPopupInfo')
        self.window = tree.part('modulePopUp', [
            tree.text('moduleLabel', 'AX Remote Flak Munitions'), tree.text('moduleSubLabel', 'Ship Required'),
            tree.part('_list', [tree.part(None, [info, self.perks])])], 'x::ModuleManagementPopup')
        self.ancestors = ((self.window, 'x::ModuleManagementPopup'),)

    def test_every_material_with_what_is_needed_and_what_is_there(self):
        reading = read(synthesis, self.tree, self.perks, 'Perks', self.ancestors)
        self.assertEqual(reading.texts, self.RECIPE)
        self.assertEqual(reading.lines, (*self.RECIPE, 'Materials make ammunition.', 'Basic gives half of it.'))

    def test_the_buttons_know_the_title(self):
        self.assertEqual(window_title(self.tree, self.ancestors), 'AX Remote Flak Munitions, Ship Required')
        self.assertIsNone(window_title(self.tree, ()))

    def test_a_row_says_which_versions_can_be_made(self):
        for lights, spoken in (((False, False, False), 'unavailable'), ((True, False, False), 'Basic available'),
                               ((True, True, True), 'Basic, Standard and Premium available')):
            obj = {'values': {'_data': {f'grade{i}Available': light for i, light in enumerate(lights)}}}
            reading = read(synthesis, self.tree, {}, 'PerkListRow', (), ('FSD Injection',), obj=obj)
            self.assertEqual((reading.texts, reading.lines), (('FSD Injection', spoken), ()))
        self.assertEqual(read(synthesis, self.tree, {}, 'PerkListRow', (), ('FSD Injection',)).texts, ('FSD Injection',))

    def test_other_parts_are_left_alone(self):
        self.assertEqual(read(synthesis, self.tree, {}, 'Button', (), ('Cargo',)), Reading(texts=('Cargo',)))


if __name__ == '__main__':
    unittest.main()
