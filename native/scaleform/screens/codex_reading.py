"""Codex: the page beside a list, one fact a line.

Build b1e9c86c, recorded on 2026-12-26. ``contentContainer`` holds the page of the group under the focus.
On the stats screen it is made of ``StatisticsGrid`` parts, each with a heading and a grid of ``Statistic``.
The Session Log shows the details of the entry that Space opened, wherever the focus is. The game marks that entry
as toggled, but not the one that is open from the start. Its title and its last time are those of the details.
The Knowledge Base, the Pilot's Handbook and the Archive have a page of titles, texts and captioned pictures.
``missingDataWarning`` stands in for an empty page. An Archive with entries has not been seen yet.
"""
from __future__ import annotations

from typing import Any

from elite_access.line_reader import split_lines
from native.scaleform._i18n import _pick
from native.scaleform.blocks import page_lines
from native.scaleform.cuts import spoken_part
from native.scaleform.dom import _collect_named_texts, _find_ancestor
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.memory import _read_field_fast
from native.scaleform.models import UISessionCache
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens._batch import _batch_from_display, _children, _class_of, _find_class, named_texts, panel_details, parts_by_name, texts_below

_SKINS = ('AbstractContainerSkin', 'ScrollPaneSkin', 'NoBackgroundScrollPaneSkin', 'TextAreaSkin')
_AROUND = ('_skinContainer', '_backButton')


def _stats_page(graph: Any, screen: dict, group: str, cache: UISessionCache | None) -> dict[str, Any]:
    page = parts_by_name(graph, screen, ('mainContent',), skip=('menu',), depth=8).get('mainContent')
    lines = page_lines(graph, page, cache, strict=False)
    others = tuple(line for line in lines if line.casefold() != group.casefold())
    # The page names its group, so numbers of the group before are noticed.
    return {'lines': others} if len(others) < len(lines) else {}


def codex_stats(focus: Focus, reading: Reading) -> bool:
    """The numbers of the focused group for Left Alt and the arrows."""
    screen = _find_ancestor(focus.ancestors, classes=('StatsScreen',))
    if screen is None:
        return False
    if focus.short_cls != 'ArticleToggleButton' or not reading.texts:
        reading.lines = _nothing_more()
        return True
    page = panel_details(focus.cache, ('codex_stats', reading.texts), quick=dict,
                         full=lambda: _stats_page(focus.graph, screen[0], reading.texts[0], focus.cache))
    reading.lines = tuple(page.get('lines') or ()) or (_pick('아직 정보 없음', 'No stats shown yet'),)
    return True


def _nothing_more() -> tuple[str, ...]:
    return (_pick('더 읽을 내용 없음', 'Nothing more to read here'),)


def _log_details(graph: Any, screen: dict, cache: UISessionCache | None) -> tuple[str, str, tuple[str, ...]]:
    """The title of the open entry, the time of its last event, and its events and sums as lines."""
    parts = parts_by_name(graph, screen, ('actionLabel', 'breakdownList', 'statisticContainer'), skip=('logsPane', 'logIcon', *_AROUND))
    last, lines = '', []
    if 'breakdownList' in parts:
        for event, _obj in _find_class(graph, parts['breakdownList'], 'SessionLogBreakdownEntry', cache, skip=_SKINS):
            texts = named_texts(graph, event)
            last = next((text for name, text in texts if name == 'timeLabel'), last)
            order = ('timeLabel', 'activityLabel', 'subActivityLabel')
            lines.append(', '.join(text for wanted in order for name, text in texts if name == wanted))
    lines += page_lines(graph, parts.get('statisticContainer'), cache, strict=False, labels=False)
    return ' '.join(texts_below(graph, parts.get('actionLabel'))), last, tuple(line for line in lines if line)


def session_log(focus: Focus, reading: Reading) -> bool:
    """An entry of the Session Log and whether it is open, or all details beside the list."""
    graph, texts, cache = focus.graph, reading.texts, focus.cache
    screen = _find_ancestor(focus.ancestors, classes=('SessionLogScreen',))
    if screen is None:
        return False
    if focus.short_cls not in ('SessionLogMainEntry', 'VBox') or not texts:
        reading.lines = _nothing_more()
        return True
    if focus.short_cls == 'VBox':
        title, _last, lines = _log_details(graph, screen[0], cache)
        if title and lines:
            reading.texts = (title, *spoken_part(graph, lines, 8))
        reading.lines = lines or texts
        return True
    marked = focus.obj is not None and _read_field_fast(graph, focus.obj, '_toggled', 'boolean', cache) is True

    def details() -> dict[str, Any]:
        title, last, lines = _log_details(graph, screen[0], cache)
        is_open = title.casefold() == texts[0].casefold() and (marked or last in texts[1:])
        return {'lines': lines if is_open else (_pick('스페이스로 열기', 'Press Space to open this entry'),)}

    # An entry can have many events, so the row is spoken before they are read. 'Open' comes from the row itself.
    page = panel_details(cache, ('codex_log', texts, marked), quick=dict, full=details)
    if marked:
        reading.texts = (*texts, _pick('열림', 'open'))
    reading.lines = tuple(page.get('lines') or ()) or (_pick('아직 정보 없음', 'No details shown yet'),)
    return True


def _paragraphs(graph: Any, node: dict) -> list[str]:
    """The sentences below a part. The game breaks lines inside a text, as between a name and its kind."""
    return [line for _name, raw in _collect_named_texts(graph, node) for piece in raw.replace('\r', '\n').split('\n')
            for line in split_lines(_clean_text_token(piece))]


def _article(graph: Any, screen: dict, cache: UISessionCache | None) -> tuple[str, tuple[str, ...]]:
    """The title of the page beside the list, and its captions and sentences in reading order."""
    parts = parts_by_name(graph, screen, ('mainContent', 'missingDataWarning', 'pageLabel'), skip=('menu', 'sidePanelContainer', *_AROUND))
    title, lines = '', []
    for box, _box in _find_class(graph, parts['mainContent'], 'Box', cache, skip=_SKINS, depth=4) if 'mainContent' in parts else ():
        rows = [row for holder in _children(graph, box) for row in _children(graph, holder)
                if row.get('kind') == 'container' and row.get('own_visible') is not False]
        for row, obj in zip(rows, _batch_from_display(graph, rows) if rows else ()):
            cls = _class_of(graph, obj, cache)
            if cls == 'TitleInfoItem' and not title:
                title = ' '.join(texts_below(graph, row))
            elif cls == 'ImageSectionItemRenderer':
                captions = texts_below(graph, row)
                if captions:
                    lines.append(f"{_pick('그림', 'Picture')}: {', '.join(captions)}")
            else:
                lines.extend(_paragraphs(graph, row))
    lines += texts_below(graph, parts.get('missingDataWarning'))
    if 'pageLabel' in parts:  # the lines are those of one page
        lines.append(f"{_pick('쪽', 'Page')} {' '.join(texts_below(graph, parts['pageLabel']))}")
    return title, tuple(lines)


def codex_article(focus: Focus, reading: Reading) -> bool:
    """Knowledge Base, Pilot's Handbook and Archive: a title on the list, and its text for the arrows.

    The page follows the focus. Going right to it reads all of it in one go.
    """
    screen = _find_ancestor(focus.ancestors, classes=('ArticleScreen', 'ArchiveScreen'))
    if screen is None:
        return False
    if focus.short_cls == 'Box':
        title, lines = _article(focus.graph, screen[0], focus.cache)
        # A heading has no full stop, and without one it would run into the text below it.
        page = ' '.join(f'{line}.' if line[-1].isalnum() or line[-1] == ')' else line for line in lines)
        reading.lines = lines or reading.texts
        reading.texts = tuple(part for part in (title, page) if part) or reading.texts
        return True
    if focus.short_cls != 'ArticleToggleButton' or not reading.texts:
        reading.lines = _nothing_more()
        return True
    page = panel_details(focus.cache, ('codex_article', reading.texts), quick=dict,
                         full=lambda: {'lines': _article(focus.graph, screen[0], focus.cache)[1]})
    reading.lines = tuple(page.get('lines') or ()) or (_pick('아직 정보 없음', 'No text shown yet'),)
    return True


def codex_topic(focus: Focus, reading: Reading) -> bool:
    """The topics of the Knowledge Base and the Pilot's Handbook, with what a topic is about for the arrows."""
    graph, texts = focus.graph, reading.texts
    screen = _find_ancestor(focus.ancestors, classes=('GuideSubjectScreen',))
    if screen is None:
        return False
    if focus.short_cls != 'GuideSubCategoryButton' or not texts:
        reading.lines = texts or _nothing_more()
        return True
    if len(texts) > 1 and texts[0] == 'Odyssey Content':  # a badge that is drawn above the name
        reading.texts = texts = (*texts[1:], texts[0])

    def about() -> dict[str, Any]:
        parts = parts_by_name(graph, screen[0], ('sectionLabel', 'subSectionDescription'), skip=('grid', *_AROUND))
        shown = ' '.join(texts_below(graph, parts.get('sectionLabel')))
        same = shown.casefold() == texts[0].casefold()
        return {'lines': tuple(_paragraphs(graph, parts['subSectionDescription'])) if same and len(parts) == 2 else ()}

    page = panel_details(focus.cache, ('codex_topic', texts), quick=dict, full=about)
    reading.lines = tuple(page.get('lines') or ()) or (_pick('아직 정보 없음', 'No text shown yet'),)
    return True


def codex_page(focus: Focus, reading: Reading) -> bool:
    """The page beside a list. Each screen of the Codex has its own."""
    return any(reader(focus, reading) for reader in (session_log, codex_article, codex_topic, codex_stats))


def codex_open(focus: Focus, reading: Reading) -> None:
    """Those that open say 'open' instead of 'selected', and every group of the others would be called selected."""
    if focus.short_cls == 'SessionLogMainEntry' or (focus.root_class == 'CodexApp' and focus.short_cls == 'DropDownButton') or (
            focus.short_cls == 'ArticleToggleButton'
            and _find_ancestor(focus.ancestors, classes=('StatsScreen', 'ArchiveScreen', 'ArticleScreen'))):
        reading.toggled = None
