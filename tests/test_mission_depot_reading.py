"""Offline regression tests for MissionDepotButton paired counts and slider deduplication (#25)."""
from __future__ import annotations

import struct
import unittest

from elite_access.i18n import use_language
from native.scaleform.models import UISessionCache
from native.scaleform.screens.mission_board import mission_board
from native.scaleform.screens.mission_depot import _read_depot_nums_batch
from native.scaleform.screens.missions_and_codex import mission_context
from native.scaleform.screens.widgets import _read_numeric_stepper_texts
from reader_calls import read

def _mission_context(graph, node, short_cls, ancestors, texts, description, cache):
    reading = read(mission_context, graph, node, short_cls, ancestors, texts, description=description, cache=cache)
    return reading.texts, reading.description


class _FakeMenu:
    def __init__(self, children_map: dict[int, list[dict]], text_map: dict[int, str]) -> None:
        self._children = children_map
        self._texts = text_map

    def children(self, node: dict) -> list[dict]:
        return list(self._children.get(node['address'], ()))

    def text(self, node: dict) -> str | None:
        return self._texts.get(node['address'])


class _FakeGraph:
    def __init__(
        self,
        objs: dict[int, dict],
        refs: dict[tuple[int, str], dict],
        values: dict[tuple[int, str], object],
        children_map: dict[int, list[dict]] | None = None,
        text_map: dict[int, str] | None = None,
    ) -> None:
        self._objs = objs
        self._refs = refs
        self._values = values
        self.nodes = {addr: {'address': addr, 'name': obj.get('name', ''), 'owner_slot': 1, 'own_visible': True} for addr, obj in objs.items()}
        self.menu = _FakeMenu(children_map or {}, text_map or {})

    def from_display(self, addr: int, _owner_slot: object = None) -> dict | None:
        return self._objs.get(addr)

    def reference(self, item: dict, name: str, **_kwargs: object) -> dict | None:
        return self._refs.get((item['address'], name))

    def value(self, item: dict, name: str, _kind: str) -> object:
        return self._values.get((item['address'], name))


def _node(addr: int, name: str, *, kind: str = 'container') -> dict:
    return {'address': addr, 'name': name, 'kind': kind, 'owner_slot': 1, 'own_visible': True}


class MissionDepotReadingTests(unittest.TestCase):
    def _pickup_page(self, left: str | None = '0/3', name: str | None = 'Collect Items') -> tuple[_FakeGraph, dict, tuple]:
        """The page of a pick-up as recorded on 2026-12-28. The amount is chosen on the next step only.

        The button has its name in a label only, beside the placeholders of the next step.
        """
        panel, mdb, pickup, delivery = _node(0x50, ''), _node(0x10, 'mainButton'), _node(0x60, ''), _node(0x70, '')
        bars = {
            0x60: (('depotType', 'Source Location'), ('locationName', 'This Station'),
                   ('keySquareDescription', 'UNITS IN SOURCE DEPOT'), *((('keySquareValue', left),) if left else ())),
            0x70: (('depotType', 'Delivery Location'), ('locationName', 'Stefansson Laboratory'),
                   ('keySquareDescription', 'TOTAL UNITS DELIVERED'), ('keySquareValue', '0/3'),
                   ('keyThresholdDescription', 'Minimum Delivery Requirement'), ('keyThresholdValue', '50%')),
        }
        children, texts = {0x50: [pickup, delivery, mdb]}, {}
        for bar, labels in bars.items():
            children[bar] = [_node(bar + i, name, kind='text') for i, (name, _text) in enumerate(labels, 1)]
            texts.update({bar + i: text for i, (_name, text) in enumerate(labels, 1)})
        labels = (('actionTitle', 'Items Delivering'), ('currentAmount', '23'), *((('baseButtonLabel', name),) if name else ()))
        children[0x10] = [_node(0x10 + i, label, kind='text') for i, (label, _text) in enumerate(labels, 1)]
        texts.update({0x10 + i: text for i, (_label, text) in enumerate(labels, 1)})
        parts = {addr: {'address': addr, 'owner_slot': 1, 'display': addr, 'name': ''} for addr in (0x50, 0x10, 0x20, 0x60, 0x70)}
        values = {'_pickUp': True, '_itemsInDepot': 0.0, '_cargoSpace': 2.0}
        graph = _FakeGraph(
            objs=parts,
            refs={(0x10, '_stepper'): parts[0x20], (0x50, 'pickup'): parts[0x60], (0x50, 'delivery'): parts[0x70]},
            values={**{(0x10, name): value for name, value in values.items()}, (0x20, '_currValue'): 0.0, (0x20, '_maxValue'): 0.0},
            children_map=children, text_map=texts,
        )
        graph.nodes.update({0x60: pickup, 0x70: delivery})
        return graph, mdb, ((panel, 'components.NewMissionBoard.components::MissionDepotPanel'),)

    def test_pickup_button_says_what_the_page_shows(self) -> None:
        for left in ('3/3', '0/3'):
            graph, mdb, ancestors = self._pickup_page(left)
            with self.subTest(left=left), use_language('en'):
                txts, _ = _mission_context(graph, mdb, 'MissionDepotButton', ancestors, ('Items Delivering', 'Collect Items', '23'), None, None)
                self.assertEqual(txts, ('Collect Items', f'Units in source depot {left}', 'Total units delivered 0/3', 'Available Cargo Space 2'))

    def test_delivery_button_says_what_the_page_shows(self) -> None:
        """Recorded on 2026-12-28 at Stefansson Laboratory. The page has no number for the source depot there."""
        graph, mdb, ancestors = self._pickup_page(left=None, name='Deliver Items')
        graph._values.update({(0x10, '_pickUp'): False, (0x10, '_itemsInCargo'): 3.0, (0x10, '_maxDeliveryItems'): 3.0})
        with use_language('en'):
            reading = read(mission_context, graph, mdb, 'MissionDepotButton', ancestors, ('Items Delivering', 'Deliver Items', '23'))
            self.assertEqual(reading.texts, ('Deliver Items', 'Total units delivered 0/3', 'Items Remaining in Cargo 3'))
            reading = read(mission_board, graph, mdb, 'MissionDepotButton', ancestors, ('Deliver Items',), obj=graph.from_display(0x10))
            self.assertEqual(reading.lines[-1], 'Items Remaining in Cargo 3')

    def test_pickup_button_never_takes_the_placeholder_of_the_next_step_as_its_name(self) -> None:
        graph, mdb, ancestors = self._pickup_page(name=None)
        with use_language('en'):
            txts, _ = _mission_context(graph, mdb, 'MissionDepotButton', ancestors, ('Items Delivering', '23', '7/', '27'), None, None)
        self.assertEqual(txts, ('Units in source depot 0/3', 'Total units delivered 0/3', 'Available Cargo Space 2'))

    def test_the_arrows_read_both_places_and_the_free_cargo_space(self) -> None:
        graph, mdb, ancestors = self._pickup_page()
        with use_language('en'):
            reading = read(mission_board, graph, mdb, 'MissionDepotButton', ancestors, ('Collect Items',), obj=graph.from_display(0x10))
        self.assertEqual(reading.lines, (
            'Source Location: This Station, Units in source depot 0/3',
            'Delivery Location: Stefansson Laboratory, Total units delivered 0/3, Minimum Delivery Requirement 50%',
            'Available Cargo Space 2'))

    def test_delivery_button_fails_closed_when_as3_numbers_missing(self) -> None:
        mdb = _node(0x10, 'mainButton')
        graph = _FakeGraph(
            objs={0x10: {'address': 0x10, 'owner_slot': 1, 'name': 'mainButton'}},
            refs={},
            values={},
        )
        dom = ('Deliver Items', '3')
        txts, desc = _mission_context(graph, mdb, 'MissionDepotButton', (), dom, 'desc', None)
        self.assertEqual(txts, dom)
        self.assertEqual(desc, 'desc')

    def test_delivery_button_fails_closed_when_only_max_delivery_readable(self) -> None:
        mdb = _node(0x10, 'mainButton')
        graph = _FakeGraph(
            objs={0x10: {'address': 0x10, 'owner_slot': 1, 'name': 'mainButton'}},
            refs={},
            values={
                (0x10, '_baseTitle'): 'Deliver Items',
                (0x10, '_pickUp'): False,
                (0x10, '_maxDeliveryItems'): 3.0,
            },
        )
        dom = ('Deliver Items', 'raw')
        for lang in ('en', 'ko'):
            with self.subTest(lang=lang), use_language(lang):
                txts, desc = _mission_context(graph, mdb, 'MissionDepotButton', (), dom, 'd', None)
                self.assertEqual(txts, dom)
                self.assertEqual(desc, 'd')

    def test_unknown_pickup_flag_fails_closed_instead_of_assuming_delivery(self) -> None:
        mdb = _node(0x10, 'mainButton')
        graph = _FakeGraph(
            objs={0x10: {'address': 0x10, 'owner_slot': 1, 'name': 'mainButton'}},
            refs={},
            values={
                (0x10, '_baseTitle'): 'Collect Items',
                (0x10, '_itemsInDepot'): 10.0,
                (0x10, '_itemsInCargo'): 2.0,
                (0x10, '_cargoSpace'): 16.0,
            },
        )
        dom = ('Collect Items', '10')
        for lang in ('en', 'ko'):
            with self.subTest(lang=lang), use_language(lang):
                txts, desc = _mission_context(graph, mdb, 'MissionDepotButton', (), dom, 'desc', None)
                self.assertEqual(txts, dom)
                self.assertEqual(desc, 'desc')

    def test_read_depot_nums_batch_falls_back_to_uint32(self) -> None:
        class _KindGraph:
            def value(self, _item: dict, name: str, kind: str) -> object:
                if name == '_itemsInDepot' and kind == 'uint32':
                    return 7
                return None

        nums, _ = _read_depot_nums_batch(_KindGraph(), {'address': 0x10}, ('_itemsInDepot',), None)
        self.assertEqual(nums['_itemsInDepot'], 7.0)

    def test_confirm_button_eliminates_stale_stepper_labelfield_ratio(self) -> None:
        mdb = _node(0x10, 'mainButton')
        confirm = _node(0x30, 'selectButton')
        stepper_node = _node(0x20, '_stepper')
        label_node = _node(0x21, 'labelField', kind='text')
        graph = _FakeGraph(
            objs={
                0x10: {'address': 0x10, 'owner_slot': 1, 'name': 'mainButton'},
                0x20: {'address': 0x20, 'owner_slot': 1, 'display': 0x20, 'name': '_stepper'},
            },
            refs={
                (0x10, '_stepper'): {'address': 0x20, 'owner_slot': 1, 'display': 0x20, 'name': '_stepper'},
            },
            values={
                (0x10, '_baseTitle'): 'Deliver Items',
                (0x20, '_currValue'): 66.0,
                (0x20, '_maxValue'): 744.0,
            },
            children_map={0x20: [label_node]},
            text_map={0x21: '61.0/744.0'},
        )
        ancestors = ((mdb, 'components.NewMissionBoard.components::MissionDepotButton'),)
        for lang in ('ko', 'en'):
            with self.subTest(lang=lang), use_language(lang):
                txts, _ = _mission_context(
                    graph, confirm, 'Button', ancestors, ('Confirm', '61.0/744.0'), None, None,
                )
                self.assertEqual(txts, ('Confirm', '66 / 744'))
                self.assertNotIn('61.0/744.0', txts)

                comma_txts, _ = _mission_context(
                    graph, confirm, 'Button', ancestors, ('Confirm', '1,000/2,000'), None, None,
                )
                self.assertEqual(comma_txts, ('Confirm', '66 / 744'))
                self.assertNotIn('1,000/2,000', comma_txts)

                # Direct stepper helper regression (including comma-grouped stale labelField)
                st_txts = _read_numeric_stepper_texts(graph, stepper_node, graph._objs[0x20], None)
                self.assertEqual(st_txts, ('66 / 744',))

                graph.menu._texts[0x21] = '1,000.0/2,000.0'
                self.assertEqual(_read_numeric_stepper_texts(graph, stepper_node, graph._objs[0x20], None), ('66 / 744',))

                # Real text labelField must still be preserved
                graph.menu._texts[0x21] = 'Volume'
                self.assertEqual(_read_numeric_stepper_texts(graph, stepper_node, graph._objs[0x20], None), ('Volume', '66 / 744'))
                graph.menu._texts[0x21] = '61.0/744.0'

    def test_format_depot_button_batches_slot_reads_including_uint32_fallback(self) -> None:
        mem: dict[int, bytes] = {}
        node_addr = 0x5000
        str_addr = 0x6000
        title_bytes = b'Deliver Cargo'
        hdr = bytearray(40)
        struct.pack_into('<Q', hdr, 0, str_addr)
        struct.pack_into('<I', hdr, 32, len(title_bytes))
        mem[node_addr] = bytes(hdr)
        mem[str_addr] = title_bytes

        as3 = 0x1000
        struct_data = bytearray(0x60)
        struct_data[0x10] = 0  # _pickUp = False
        struct.pack_into('<I', struct_data, 0x18, 5)  # _itemsInCargo uint32
        struct.pack_into('<d', struct_data, 0x20, 4.0)  # _maxDeliveryItems number
        struct.pack_into('<Q', struct_data, 0x28, node_addr)  # _baseTitle string_node
        mem[as3] = bytes(struct_data)

        stepper_as3 = 0x2000
        st_data = bytearray(0x30)
        struct.pack_into('<d', st_data, 0x10, 2.0)  # _currValue
        struct.pack_into('<d', st_data, 0x18, 4.0)  # _maxValue
        mem[stepper_as3] = bytes(st_data)

        def _read_slice(addr: int, size: int) -> bytes:
            for base, blob in mem.items():
                if base <= addr and addr + size <= base + len(blob):
                    return blob[addr - base:addr - base + size]
            raise KeyError((hex(addr), size))

        class _BatchIO:
            def __init__(self) -> None:
                self.read_many_calls = 0

            def read(self, addr: int, size: int, *_args: object) -> bytes:
                return _read_slice(addr, size)

            def read_many(self, keys: tuple[tuple[int, int, int, int, int], ...]) -> tuple[bytes, ...]:
                self.read_many_calls += 1
                return tuple(_read_slice(k[0], k[1]) for k in keys)

        mdb_obj = {'address': 0x10, 'as3': as3, 'owner_slot': 1, 'traits': 0x9001}
        st_obj = {'address': 0x20, 'as3': stepper_as3, 'owner_slot': 1, 'traits': 0x9002, 'display': 0x20}

        class _BatchGraph:
            def __init__(self) -> None:
                self.io = _BatchIO()
                self.nodes = {
                    0x10: {'address': 0x10, 'name': 'mainButton', 'owner_slot': 1, 'own_visible': True},
                    0x20: {'address': 0x20, 'name': '_stepper', 'owner_slot': 1, 'own_visible': True},
                }
                self.menu = _FakeMenu({}, {})

            def from_display(self, addr: int, _owner_slot: object = None) -> dict | None:
                return {0x10: mdb_obj, 0x20: st_obj}.get(addr)

            def ensure_catalog(self, traits: int, _as3: int) -> dict:
                if traits == 0x9001:
                    return {'containers': [{'slots': [
                        {'name': '_pickUp', 'storage': 'boolean', 'offset_or_index': 0x10},
                        {'name': '_itemsInCargo', 'storage': 'uint32', 'offset_or_index': 0x18},
                        {'name': '_maxDeliveryItems', 'storage': 'number', 'offset_or_index': 0x20},
                        {'name': '_baseTitle', 'storage': 'string_node', 'offset_or_index': 0x28},
                    ]}]}
                return {'containers': [{'slots': [
                    {'name': '_currValue', 'storage': 'number', 'offset_or_index': 0x10},
                    {'name': '_maxValue', 'storage': 'number', 'offset_or_index': 0x18},
                ]}]}

            def reference(self, item: dict, name: str, **_kwargs: object) -> dict | None:
                if item['as3'] == as3 and name == '_stepper':
                    return st_obj
                return None

        graph = _BatchGraph()
        cache = UISessionCache()
        mdb = _node(0x10, 'mainButton')
        with use_language('en'):
            txts, _ = _mission_context(graph, mdb, 'MissionDepotButton', (), ('Deliver Cargo',), None, cache)
            self.assertEqual(txts, ('Items Remaining in Cargo 5',))
        self.assertGreaterEqual(graph.io.read_many_calls, 2)

    def test_confirm_button_deduplicates_stale_ratio_and_cancel_skips_stepper(self) -> None:
        mdb = _node(0x10, 'mainButton')
        confirm = _node(0x30, 'selectButton')
        cancel = _node(0x31, 'cancel')
        graph = _FakeGraph(
            objs={
                0x10: {'address': 0x10, 'owner_slot': 1, 'name': 'mainButton'},
                0x20: {'address': 0x20, 'owner_slot': 1, 'display': 0x20, 'name': '_stepper'},
            },
            refs={(0x10, '_stepper'): {'address': 0x20, 'owner_slot': 1, 'display': 0x20, 'name': '_stepper'}},
            values={
                (0x10, '_baseTitle'): 'Deliver Items',
                (0x20, '_currValue'): 2.0,
                (0x20, '_maxValue'): 3.0,
            },
        )
        ancestors = ((mdb, 'components.NewMissionBoard.components::MissionDepotButton'),)
        txts, _ = _mission_context(
            graph, confirm, 'Button', ancestors, ('Confirm', '1.0/3.0'), None, None,
        )
        self.assertEqual(txts, ('Confirm', '2 / 3'))
        self.assertNotIn('1.0/3.0', txts)

        cancel_txts, _ = _mission_context(
            graph, cancel, 'Button', ancestors, ('Cancel',), None, None,
        )
        self.assertEqual(cancel_txts, ('Cancel',))


if __name__ == '__main__':
    unittest.main()
