"""Codex: the numbers beside the groups of the stats screen, as recorded on 2026-12-26."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.i18n import use_language
from native.scaleform.focus_format import format_ui_focus
from native.scaleform.models import UIFocusSnapshot
from native.scaleform.reading import Reading
from native.scaleform.screens.codex_reading import codex_article, codex_topic, codex_stats, session_log
from reader_calls import read
from scaleform_tree import Tree


class _Stats(Tree):
    def __init__(self, *grids):
        super().__init__()
        pane = self.part('mainContent', [self.part(None, [self.part(None, [self.part(None, [
            self.grid(*grid) for grid in grids])], 'core.components::Box')])], 'core.components::VDataPane')
        page = self.part('contentContainer', [self.part(None, [self.part(None, [self.part(None, [pane])], 'x::VBox')])], 'x::Canvas')
        menu = self.part('menu', [self.part(None, [self.text('labelField', 'Balance')])], 'x::VList')
        self.screen = self.part(None, [self.part(None, [self.part(None, [self.part(None, [menu, page])], 'x::HBox')])],
                                'screens::StatsScreen')

    def grid(self, heading, *stats):
        rows = [self.part(None, [self.text('labelField', label), self.text('valueField', value)], 'x::Statistic')
                for label, value in stats]
        left = self.part('headingLeft', [self.part(None, [self.text('textField', heading)])], 'x::Label')
        grid = self.part('grid', [self.part(None, [self.part('_itemRendererContainer', rows)])], 'x::VGridList')
        return self.part(None, [self.part(None, [self.part('headingContainer', [self.part(None, [left])], 'x::HBox'), grid])],
                         'x::StatisticsGrid')

    def lines(self, group, short_cls='ArticleToggleButton'):
        return read(codex_stats, self, {}, short_cls, ((self.screen, 'screens::StatsScreen'),), (group,)).lines


class CodexStatsTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(use_language('en'))
        self.stats = _Stats(('Balance\r', ('Current assets\r', '974,105 Cr\r'), ('Insurance claims\r', '0\r')),
                            ('Ships\r', ('Total Ships Owned\r', '1\r')))

    def test_every_number_is_a_line(self):
        self.assertEqual(self.stats.lines('Balance'), (
            'Current assets: 974,105 Cr', 'Insurance claims: 0', 'Ships', 'Total Ships Owned: 1'))

    def test_the_numbers_of_the_group_before_are_not_read(self):
        self.assertEqual(self.stats.lines('Combat'), ('No stats shown yet',))

    def test_the_arrows_stay_with_the_mod_only_on_this_screen(self):
        self.assertEqual(self.stats.lines('Back', 'Button'), ('Nothing more to read here',))
        self.assertEqual(read(codex_stats, self.stats, {}, 'CodexButton', (), ('Stats',)).lines, ())


class _Log(Tree):
    """The details are those of 'Travel to Matet' at 19:13."""

    def __init__(self):
        super().__init__()
        event = self.part(None, [self.text('activityLabel', 'Docked at station'), self.text('timeLabel', '19:13'),
                                 self.text('subActivityLabel', 'Coelho Station')], 'x::SessionLogBreakdownEntry')
        stat = self.part('stat0', [self.text('labelField', 'Total Jumps\r'), self.text('valueField', '0\r')], 'x::Statistic')
        details = self.part(None, [self.part(None, [
            self.part(None, [self.part(None, [self.part('actionLabel', [self.text('textField', 'Travel to Matet\r')])])], 'x::HBox'),
            self.part('breakdownList', [self.part(None, [self.part(None, [self.part(None, [event])], 'x::Box')])], 'x::VDataPane'),
            self.part('statisticContainer', [self.part(None, [self.part(None, [stat])])], 'x::VBox')])], 'x::VBox')
        self.screen = self.part(None, [self.part(None, [self.part('logsPane'), details])], 'screens::SessionLogScreen')

    def read(self, *texts, short_cls='SessionLogMainEntry', marked=False):
        obj = {'values': {'_toggled': marked}, 'class': 'x'}
        reading = read(session_log, self, {}, short_cls, ((self.screen, 'screens::SessionLogScreen'),), texts, obj=obj)
        return reading.texts, reading.lines


class SessionLogTests(unittest.TestCase):
    LINES = ('19:13, Docked at station, Coelho Station', 'Total Jumps: 0')

    def setUp(self):
        self.enterContext(use_language('en'))
        self.log = _Log()

    def test_the_open_entry_says_so_and_reads_its_details(self):
        row = ('Travel to Matet', '1 Hours Ago', '19:13')
        # The entry that is open from the start has no mark.
        self.assertEqual(self.log.read(*row), (row, self.LINES))
        self.assertEqual(self.log.read(*row, marked=True), ((*row, 'open'), self.LINES))

    def test_another_entry_does_not_read_the_details_of_the_open_one(self):
        for row in (('Travel to Matet', '1 Hours Ago', '19:09'), ('Discoveries at Matet', '1 Hours Ago', '19:13')):
            self.assertEqual(self.log.read(*row), (row, ('Press Space to open this entry',)))

    def test_the_details(self):
        self.assertEqual(self.log.read('Travel to Matet', short_cls='VBox'), (('Travel to Matet', *self.LINES), self.LINES))

    def test_other_screens_are_left_alone(self):
        self.assertEqual(read(session_log, self.log, {}, 'VBox', (), ('Text',)), Reading(texts=('Text',)))


class _Pages(Tree):
    """The layout of an article: titles on the left and a page of texts and pictures beside them."""

    def around(self, part, *names):
        for name in names:
            part = self.part(name, [self.part(None, [part])], 'x::VBox')
        return part

    def article(self, *rows, screen='ArticleScreen', empty=False, page=None):
        box = self.part(None, [self.part(None, rows)], 'x::Box')
        main = self.part('mainContent', [self.part(None, [box])], 'x::VDataPane')
        warning = self.part('missingDataWarning', [self.text(None, 'There are no entries to display.')], visible=empty)
        pages = self.part('pageLabel', [self.text(None, page or '0/0')], visible=page is not None)
        content = self.part('contentContainer', [self.part(None, [self.around(main, None), warning, pages])], 'x::Canvas')
        menu = self.part('menu', [self.text('labelField', 'Introduction')])
        self.screen = self.around(self.part(None, [menu, content]), None, None)
        self.name = f'screens::{screen}'
        return self

    def row(self, cls, *texts):
        return self.part(None, [self.part(None, [self.text(None, text) for text in texts])], f'x::{cls}')

    def read(self, short_cls, *texts, reader=codex_article):
        reading = read(reader, self, {}, short_cls, ((self.screen, self.name),), texts)
        return reading.texts, reading.lines


class CodexPlaceTests(unittest.TestCase):
    def test_the_codex_says_no_place_in_a_list(self):
        self.enterContext(use_language('en'))
        snap = UIFocusSnapshot(
            screen_kind='codex', root_class='CodexApp', screen_label='Codex', section_name=None, section_label=None,
            popup_label=None, control_name=None, control_class='x::ArticleToggleButton', texts=('Balance',), focused_index=0)
        self.assertEqual(format_ui_focus(snap), 'Codex, Balance')


class CodexArticleTests(unittest.TestCase):
    EMPTY = 'There are no entries to display.'

    def setUp(self):
        self.enterContext(use_language('en'))
        self.pages = _Pages()
        row = self.pages.row
        self.rows = (row('TitleInfoItem', 'Essential Equipment'), row('ImageSectionItemRenderer', 'MINING LASER', 'REFINERY'),
                     row('TextSectionItemRenderer', 'MINING LASER\rHardpoint'),
                     row('TextSectionItemRenderer', 'Carves out resources. Analysis mode must be activated.'))
        self.lines = ('Picture: MINING LASER, REFINERY', 'MINING LASER', 'Hardpoint', 'Carves out resources.',
                      'Analysis mode must be activated.')

    def test_a_title_is_short_and_the_arrows_read_its_text(self):
        self.assertEqual(self.pages.article(*self.rows).read('ArticleToggleButton', 'Essential Equipment'),
                         (('Essential Equipment',), self.lines))

    def test_the_page_reads_in_one_go(self):
        texts, lines = self.pages.article(*self.rows).read('Box')
        self.assertEqual((texts, lines), (
            ('Essential Equipment', 'Picture: MINING LASER, REFINERY. MINING LASER. Hardpoint. Carves out resources. '
             'Analysis mode must be activated.'), self.lines))

    def test_one_page_of_several_says_so(self):
        self.assertEqual(self.pages.article(*self.rows, page='1/3').read('Box')[1][-1], 'Page 1/3')

    def test_an_empty_group_of_the_archive(self):
        pages = self.pages.article(screen='ArchiveScreen', empty=True)
        self.assertEqual(pages.read('ArticleToggleButton', 'Thargoid'), (('Thargoid',), (self.EMPTY,)))
        self.assertEqual(pages.read('Box'), ((self.EMPTY,), (self.EMPTY,)))

    def test_a_topic_reads_what_it_is_about(self):
        tree = self.pages
        about = tree.part('contentContainer', [tree.part(None, [
            tree.part('sectionLabel', [tree.text(None, 'Settlements')]),
            tree.part('subSectionDescription', [tree.text(None, 'A guide to settlements.')])])])
        tree.screen, tree.name = tree.around(tree.part(None, [tree.part('grid'), about]), None), 'screens::GuideSubjectScreen'
        self.assertEqual(tree.read('GuideSubCategoryButton', 'Odyssey Content', 'Settlements', reader=codex_topic),
                         (('Settlements', 'Odyssey Content'), ('A guide to settlements.',)))
        self.assertEqual(tree.read('GuideSubCategoryButton', 'Maps', reader=codex_topic), (('Maps',), ('No text shown yet',)))


if __name__ == '__main__':
    unittest.main()
