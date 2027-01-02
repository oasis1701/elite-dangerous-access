"""Offline unit tests for opt-in anonymized EDDN contributor (KO & EN)."""
from __future__ import annotations

import gzip
import io
import json
from pathlib import Path
import queue
import tempfile
import threading
from types import SimpleNamespace
import unittest
import urllib.error

from elite_access.eddn_contributor import (
    EDDN_GATEWAY_URL,
    EDDN_SOFTWARE_NAME,
    EDDN_SOFTWARE_VERSION,
    SCHEMA_COMMODITY_V3,
    SCHEMA_JOURNAL_V1,
    SCHEMA_OUTFITTING_V2,
    SCHEMA_SHIPYARD_V2,
    EddnContributor,
    anonymize_uploader_id,
    is_live_game_version,
    normalize_commodity_name,
)
from elite_access.launcher_settings import LauncherSettings
from elite_access.runtime.poll_loop import note_eddn_uploads
from elite_access.runtime.worker import ProductWorker


class EddnContributorTests(unittest.TestCase):
    def _make_recording_transport(self, *, status: int = 200, error: Exception | None = None):
        uploads: list[tuple[str, dict, dict[str, str]]] = []

        def _transport(url: str, body: bytes, headers: dict[str, str], timeout_s: float) -> int:
            self.assertEqual(headers.get('Content-Encoding'), 'gzip')
            self.assertIn(EDDN_SOFTWARE_NAME, headers.get('User-Agent', ''))
            self.assertGreater(timeout_s, 0.0)
            decoded = json.loads(gzip.decompress(body).decode('utf-8'))
            if error is not None:
                raise error
            uploads.append((url, decoded, dict(headers)))
            return status

        return uploads, _transport

    def test_helpers_anonymization_live_version_and_commodity_normalization(self) -> None:
        uid = anonymize_uploader_id('CMDR Sheldon')
        self.assertEqual(len(uid), 32)
        self.assertNotIn('Sheldon', uid)
        self.assertEqual(uid, anonymize_uploader_id('CMDR Sheldon'))
        self.assertEqual(anonymize_uploader_id('  '), '')

        self.assertTrue(is_live_game_version('4.4.2.1'))
        self.assertTrue(is_live_game_version('4.5.0.0'))
        self.assertFalse(is_live_game_version('3.8.0.409'))
        self.assertFalse(is_live_game_version('4.5.0.0 Beta 1'))
        self.assertFalse(is_live_game_version('4.0.0.0 Alpha'))
        self.assertFalse(is_live_game_version(''))
        self.assertFalse(is_live_game_version(None))

        self.assertEqual(normalize_commodity_name('$Gold_Name;'), 'gold')
        self.assertEqual(normalize_commodity_name('$palladium_name;'), 'palladium')
        self.assertEqual(normalize_commodity_name('HydrogenFuel'), 'hydrogenfuel')
        self.assertEqual(normalize_commodity_name(''), '')

    def test_disabled_by_default_spawns_no_thread_and_never_uploads(self) -> None:
        uploads, transport = self._make_recording_transport()
        contrib = EddnContributor(transport=transport)
        self.addCleanup(contrib.close)

        self.assertFalse(contrib.enabled)
        self.assertIsNone(contrib._thread)
        self.assertFalse(contrib.on_journal_event({
            'timestamp': '2026-12-15T08:00:00Z',
            'event': 'Fileheader',
            'gameversion': '4.4.2.1',
            'build': 'r305123/r0',
            'Horizons': True,
            'Odyssey': True,
        }))
        self.assertFalse(contrib.on_journal_event({
            'timestamp': '2026-12-15T08:00:05Z',
            'event': 'FSDJump',
            'StarSystem': 'Sol',
            'StarPos': [0.0, 0.0, 0.0],
            'SystemAddress': 10477373803,
        }))
        self.assertIsNone(contrib._thread)
        self.assertEqual(uploads, [])

    def test_journal_v1_scrubs_localised_and_disallowed_fields_and_injects_context(self) -> None:
        uploads, transport = self._make_recording_transport()
        contrib = EddnContributor(enabled=True, transport=transport)
        self.addCleanup(contrib.close)

        contrib.on_journal_event({
            'timestamp': '2026-12-15T08:00:00Z',
            'event': 'Fileheader',
            'gameversion': '4.4.2.1',
            'build': 'r305123/r0',
            'Horizons': True,
            'Odyssey': False,
        })
        contrib.on_journal_event({
            'timestamp': '2026-12-15T08:00:01Z',
            'event': 'LoadGame',
            'FID': 'F1234567',
            'Commander': 'SecretCmdrName',
            'Horizons': True,
            'Odyssey': False,
            'GameMode': 'Solo',
        })
        enq_jump = contrib.on_journal_event({
            'timestamp': '2026-12-15T08:01:00Z',
            'event': 'FSDJump',
            'StarSystem': 'Sol',
            'StarPos': [0.0, 0.0, 0.0],
            'SystemAddress': 10477373803,
            'SystemAllegiance': 'Federation',
            'SystemEconomy': '$economy_Service;',
            'SystemEconomy_Localised': 'Service',
            'FuelUsed': 1.25,
            'FuelLevel': 14.75,
            'JumpDist': 8.42,
            'BoostUsed': True,
            'Wanted': True,
            'ActiveFine': True,
            'Factions': [{
                'Name': 'Mother Gaia',
                'FactionState': 'Boom',
                'FactionState_Localised': 'Boom',
                'MyReputation': 88.5,
                'HomeSystem': 'Sol',
                'HappiestSystem': 'Sol',
                'SquadronFaction': True,
            }],
        })
        self.assertTrue(enq_jump)

        # Docked event missing StarPos gets StarPos injected from FSDJump context
        enq_dock = contrib.on_journal_event({
            'timestamp': '2026-12-15T08:02:00Z',
            'event': 'Docked',
            'StationName': 'Abraham Lincoln',
            'MarketID': 128000001,
            'StarSystem': 'Sol',
            'SystemAddress': 10477373803,
            'StationEconomy': '$economy_Service;',
            'StationEconomy_Localised': 'Service',
            'StationEconomies': [{'Name': '$economy_Service;', 'Name_Localised': 'Service', 'Proportion': 1.0}],
            'ActiveFine': True,
            'CockpitBreach': True,
            'Wanted': False,
        })
        self.assertTrue(enq_dock)

        # Unlisted personal event must be ignored
        self.assertFalse(contrib.on_journal_event({
            'timestamp': '2026-12-15T08:02:10Z',
            'event': 'MissionAccepted',
            'Name': 'Mission_Courier',
        }))

        # Duplicate exact Docked payload is deduplicated
        self.assertFalse(contrib.on_journal_event({
            'timestamp': '2026-12-15T08:02:00Z',
            'event': 'Docked',
            'StationName': 'Abraham Lincoln',
            'MarketID': 128000001,
            'StarSystem': 'Sol',
            'SystemAddress': 10477373803,
            'StationEconomy': '$economy_Service;',
            'StationEconomy_Localised': 'Service',
            'StationEconomies': [{'Name': '$economy_Service;', 'Name_Localised': 'Service', 'Proportion': 1.0}],
        }))

        self.assertTrue(contrib.flush(timeout_s=2.0))
        self.assertEqual(len(uploads), 2)

        url0, env0, _hdr0 = uploads[0]
        self.assertEqual(url0, EDDN_GATEWAY_URL)
        self.assertEqual(env0['$schemaRef'], SCHEMA_JOURNAL_V1)
        self.assertEqual(env0['header']['uploaderID'], anonymize_uploader_id('F1234567'))
        self.assertNotIn('SecretCmdrName', json.dumps(env0))
        self.assertEqual(env0['header']['softwareName'], EDDN_SOFTWARE_NAME)
        self.assertEqual(env0['header']['softwareVersion'], EDDN_SOFTWARE_VERSION)
        self.assertEqual(env0['header']['gameversion'], '4.4.2.1')
        self.assertEqual(env0['header']['gamebuild'], 'r305123/r0')

        m0 = env0['message']
        self.assertEqual(m0['event'], 'FSDJump')
        self.assertTrue(m0['horizons'])
        self.assertFalse(m0['odyssey'])
        for forbidden in ('FuelUsed', 'FuelLevel', 'JumpDist', 'BoostUsed', 'Wanted', 'ActiveFine', 'SystemEconomy_Localised'):
            self.assertNotIn(forbidden, m0)
        fac0 = m0['Factions'][0]
        self.assertEqual(fac0['Name'], 'Mother Gaia')
        for f_bad in ('MyReputation', 'HomeSystem', 'HappiestSystem', 'SquadronFaction', 'FactionState_Localised'):
            self.assertNotIn(f_bad, fac0)

        m1 = uploads[1][1]['message']
        self.assertEqual(m1['event'], 'Docked')
        self.assertEqual(m1['StarPos'], [0.0, 0.0, 0.0])
        self.assertNotIn('ActiveFine', m1)
        self.assertNotIn('CockpitBreach', m1)
        self.assertNotIn('Name_Localised', m1['StationEconomies'][0])
        self.assertEqual(contrib.status()['sent'], 2)

    def test_commodity_outfitting_and_shipyard_schemas_and_mid_session_seed(self) -> None:
        uploads, transport = self._make_recording_transport()
        with tempfile.TemporaryDirectory() as td:
            jdir = Path(td)
            # Seed mid-session from existing Journal log
            (jdir / 'Journal.2026-12-15T080000.01.log').write_text(
                '\n'.join([
                    json.dumps({'timestamp': '2026-12-15T08:00:00Z', 'event': 'Fileheader', 'gameversion': '4.4.2.1', 'build': 'r305123/r0', 'Horizons': True, 'Odyssey': True}),
                    json.dumps({'timestamp': '2026-12-15T08:00:01Z', 'event': 'LoadGame', 'FID': 'F999', 'Commander': 'PilotX', 'Horizons': True, 'Odyssey': True, 'GameMode': 'Solo'}),
                ]) + '\n',
                encoding='utf-8',
            )
            (jdir / 'Market.json').write_text(json.dumps({
                'timestamp': '2026-12-15T08:05:00Z',
                'event': 'Market',
                'MarketID': 3228822784,
                'StationName': 'Abraham Lincoln',
                'StationType': 'Orbis',
                'StarSystem': 'Sol',
                'Items': [
                    {
                        'id': 128049152,
                        'Name': '$Gold_Name;',
                        'Name_Localised': 'Gold',
                        'Category': '$MARKET_category_metals;',
                        'BuyPrice': 46000,
                        'SellPrice': 45000,
                        'MeanPrice': 45500,
                        'StockBracket': 2,
                        'DemandBracket': 0,
                        'Stock': 1200,
                        'Demand': 1,
                        'Consumer': False,
                        'Producer': True,
                        'Rare': False,
                    },
                    {
                        'id': 128049999,
                        'Name': '$Drones_Name;',
                        'Category': '$MARKET_category_nonmarketable;',
                        'BuyPrice': 101,
                        'SellPrice': 101,
                        'MeanPrice': 101,
                        'StockBracket': 2,
                        'DemandBracket': 0,
                        'Stock': 999,
                        'Demand': 0,
                    },
                    {
                        'id': 128049888,
                        'Name': '$Narcotics_Name;',
                        'Category': '$MARKET_category_legal_drugs;',
                        'Legality': 'Illegal',
                        'BuyPrice': 0,
                        'SellPrice': 9000,
                        'MeanPrice': 5000,
                        'StockBracket': 0,
                        'DemandBracket': 2,
                        'Stock': 0,
                        'Demand': 50,
                    },
                ],
            }), encoding='utf-8')
            (jdir / 'Outfitting.json').write_text(json.dumps({
                'timestamp': '2026-12-15T08:05:10Z',
                'event': 'Outfitting',
                'MarketID': 3228822784,
                'StationName': 'Abraham Lincoln',
                'StarSystem': 'Sol',
                'Items': [
                    {'id': 1, 'Name': 'Int_Engine_Size3_Class5', 'BuyPrice': 500000},
                    {'id': 2, 'Name': 'Hpt_PulseLaser_Fixed_Small', 'BuyPrice': 2200},
                    {'id': 3, 'Name': 'Sidewinder_Armour_Grade2', 'BuyPrice': 12000},
                    {'id': 4, 'Name': 'PaintJob_Sidewinder_Red', 'BuyPrice': 0},
                    {'id': 5, 'Name': 'Hpt_PowerPlay_Special', 'sku': 'POWERPLAY_ONLY', 'BuyPrice': 1000},
                ],
            }), encoding='utf-8')
            (jdir / 'Shipyard.json').write_text(json.dumps({
                'timestamp': '2026-12-15T08:05:20Z',
                'event': 'Shipyard',
                'MarketID': 3228822784,
                'StationName': 'Abraham Lincoln',
                'StarSystem': 'Sol',
                'PriceList': [
                    {'id': 1, 'ShipType': 'SideWinder', 'ShipPrice': 32000},
                    {'id': 2, 'ShipType': 'CobraMkIII', 'ShipPrice': 349718},
                    {'id': 3, 'ShipType': 'CobraMkIV', 'ShipPrice': 764720},
                ],
            }), encoding='utf-8')

            contrib = EddnContributor(enabled=True, journal_dir=jdir, transport=transport)
            self.addCleanup(contrib.close)

            self.assertTrue(contrib.on_journal_event({'timestamp': '2026-12-15T08:05:00Z', 'event': 'Market', 'MarketID': 3228822784}))
            # Mismatched MarketID must fail closed
            self.assertFalse(contrib.on_journal_event({'timestamp': '2026-12-15T08:05:01Z', 'event': 'Market', 'MarketID': 999999}))
            self.assertTrue(contrib.on_journal_event({'timestamp': '2026-12-15T08:05:10Z', 'event': 'Outfitting', 'MarketID': 3228822784}))
            self.assertTrue(contrib.on_journal_event({'timestamp': '2026-12-15T08:05:20Z', 'event': 'Shipyard', 'MarketID': 3228822784}))
            self.assertTrue(contrib.flush(timeout_s=2.0))

        self.assertEqual(len(uploads), 3)
        by_schema = {env['$schemaRef']: env['message'] for _u, env, _h in uploads}
        self.assertIn(SCHEMA_COMMODITY_V3, by_schema)
        self.assertIn(SCHEMA_OUTFITTING_V2, by_schema)
        self.assertIn(SCHEMA_SHIPYARD_V2, by_schema)

        cmsg = by_schema[SCHEMA_COMMODITY_V3]
        self.assertEqual(cmsg['systemName'], 'Sol')
        self.assertEqual(cmsg['stationName'], 'Abraham Lincoln')
        self.assertEqual(cmsg['marketId'], 3228822784)
        self.assertEqual(len(cmsg['commodities']), 1)
        self.assertEqual(set(cmsg['commodities'][0].keys()), {
            'name', 'meanPrice', 'buyPrice', 'stock', 'stockBracket', 'sellPrice', 'demand', 'demandBracket',
        })
        self.assertEqual(cmsg['commodities'][0]['name'], 'gold')

        omsg = by_schema[SCHEMA_OUTFITTING_V2]
        self.assertEqual(omsg['modules'], [
            'Hpt_PulseLaser_Fixed_Small',
            'Int_Engine_Size3_Class5',
            'Sidewinder_Armour_Grade2',
        ])

        smsg = by_schema[SCHEMA_SHIPYARD_V2]
        self.assertEqual(smsg['ships'], ['CobraMkIII', 'SideWinder'])

    def test_legacy_beta_and_cqc_fail_closed_and_backoff_handles_errors(self) -> None:
        uploads, transport = self._make_recording_transport()
        contrib = EddnContributor(enabled=True, transport=transport)
        self.addCleanup(contrib.close)

        # Legacy 3.8 rejected
        contrib.on_journal_event({'timestamp': '2026-12-15T08:00:00Z', 'event': 'Fileheader', 'gameversion': '3.8.0.409'})
        self.assertFalse(contrib.on_journal_event({
            'timestamp': '2026-12-15T08:00:05Z', 'event': 'FSDJump',
            'StarSystem': 'Sol', 'StarPos': [0.0, 0.0, 0.0], 'SystemAddress': 1,
        }))

        # Live 4.x in CQC rejected
        contrib.on_journal_event({'timestamp': '2026-12-15T08:00:06Z', 'event': 'LoadGame', 'gameversion': '4.4.2.1', 'GameMode': 'CQC'})
        self.assertFalse(contrib.on_journal_event({
            'timestamp': '2026-12-15T08:00:07Z', 'event': 'FSDJump',
            'StarSystem': 'Sol', 'StarPos': [0.0, 0.0, 0.0], 'SystemAddress': 1,
        }))
        self.assertEqual(uploads, [])

        # Live toggle off stops thread cleanly
        contrib.set_enabled(False)
        self.assertFalse(contrib.enabled)
        self.assertIsNone(contrib._thread)

        # Transport error increments failed count & engages backoff without raising
        now_t = [100.0]
        _u2, err_transport = self._make_recording_transport(
            error=urllib.error.HTTPError(EDDN_GATEWAY_URL, 429, 'Too Many Requests', {}, None),
        )
        c_err = EddnContributor(enabled=True, transport=err_transport, clock=lambda: now_t[0])
        self.addCleanup(c_err.close)
        c_err.on_journal_event({'timestamp': '2026-12-15T08:00:00Z', 'event': 'Fileheader', 'gameversion': '4.4.2.1'})
        self.assertTrue(c_err.on_journal_event({
            'timestamp': '2026-12-15T08:00:05Z', 'event': 'FSDJump',
            'StarSystem': 'Sol', 'StarPos': [0.0, 0.0, 0.0], 'SystemAddress': 1,
        }))
        self.assertTrue(c_err.flush(timeout_s=2.0))
        st = c_err.status()
        self.assertEqual(st['sent'], 0)
        self.assertEqual(st['failed'], 1)
        self.assertEqual(st['last_error'], 'http_429')

    _T = '2026-12-31T16:00:00Z'

    def _started(self, **kwargs):
        """A contributor for a commander who has loaded into HERE."""
        uploads, transport = self._make_recording_transport(**kwargs)
        contrib = EddnContributor(enabled=True, transport=transport)
        self.addCleanup(contrib.close)
        for event in (
            {'event': 'Fileheader', 'gameversion': '4.5.0.2', 'build': 'r337764/r0 ', 'Odyssey': True},
            {'event': 'LoadGame', 'FID': 'F1', 'Horizons': True, 'Odyssey': True},
            {'event': 'Location', 'StarSystem': 'HERE', 'SystemAddress': 1, 'StarPos': [1.0, 2.0, 3.0]},
        ):
            contrib.on_journal_event({'timestamp': self._T, **event})
        self.assertTrue(contrib.flush())
        contrib.drain_notes()
        uploads.clear()
        return contrib, uploads

    def _mapped(self, address: int = 1) -> dict:
        return {'timestamp': self._T, 'event': 'SAASignalsFound', 'BodyName': 'HERE 1',
                'SystemAddress': address, 'BodyID': 1, 'Signals': []}

    def test_other_systems_in_the_journal_do_not_move_the_ship(self) -> None:
        for other in (
            {'event': 'CarrierLocation', 'StarSystem': 'CARRIER', 'SystemAddress': 2},
            {'event': 'StartJump', 'JumpType': 'Hyperspace', 'StarSystem': 'NEXT', 'SystemAddress': 3},
            {'event': 'FSDTarget', 'Name': 'NEXT', 'SystemAddress': 3},
        ):
            with self.subTest(other=other['event']):
                contrib, uploads = self._started()
                contrib.on_journal_event({'timestamp': self._T, **other})
                self.assertTrue(contrib.on_journal_event(self._mapped()))
                self.assertTrue(contrib.flush())
                message = uploads[0][1]['message']
                self.assertEqual((message['StarSystem'], message['SystemAddress'], message['StarPos']),
                                 ('HERE', 1, [1.0, 2.0, 3.0]))

    def test_an_event_from_another_system_is_not_given_this_place(self) -> None:
        contrib, uploads = self._started()
        self.assertFalse(contrib.on_journal_event(self._mapped(address=2)))
        self.assertFalse(contrib.on_journal_event({
            'timestamp': self._T, 'event': 'Scan', 'BodyName': 'THERE 1', 'StarSystem': 'THERE', 'SystemAddress': 2}))
        self.assertTrue(contrib.flush())
        self.assertEqual(uploads, [])
        self.assertEqual([(n['event'], n['result']) for n in contrib.drain_notes()],
                         [('SAASignalsFound', 'skipped'), ('Scan', 'skipped')])

    def test_the_build_is_sent_as_it_stands_and_the_flags_come_from_loadgame(self) -> None:
        uploads, transport = self._make_recording_transport()
        contrib = EddnContributor(enabled=True, transport=transport)
        self.addCleanup(contrib.close)
        jump = {'timestamp': self._T, 'event': 'FSDJump', 'StarSystem': 'A', 'SystemAddress': 1, 'StarPos': [0.0, 0.0, 0.0]}
        contrib.on_journal_event({'timestamp': self._T, 'event': 'Fileheader', 'gameversion': '4.5.0.2',
                                  'build': 'r337764/r0 ', 'Odyssey': True})
        contrib.on_journal_event(jump)
        contrib.on_journal_event({'timestamp': self._T, 'event': 'LoadGame', 'Horizons': True, 'Odyssey': False})
        contrib.on_journal_event({**jump, 'StarSystem': 'B', 'SystemAddress': 2})
        self.assertTrue(contrib.flush())
        before, after = (env for _url, env, _headers in uploads)
        self.assertEqual(before['header']['gamebuild'], 'r337764/r0 ')
        self.assertNotIn('odyssey', before['message'])
        self.assertIs(after['message']['odyssey'], False)
        self.assertIs(after['message']['horizons'], True)

        # The second journal file of a long session has a header but no LoadGame.
        contrib.on_journal_event({'timestamp': self._T, 'event': 'Fileheader', 'gameversion': '4.5.0.2',
                                  'build': 'r337764/r0 ', 'Odyssey': True})
        contrib.on_journal_event({**jump, 'StarSystem': 'C', 'SystemAddress': 3})
        self.assertTrue(contrib.flush())
        self.assertIs(uploads[-1][1]['message']['odyssey'], False)

    def test_every_upload_leaves_a_note_with_its_result(self) -> None:
        contrib, _uploads = self._started()
        contrib.on_journal_event(self._mapped())
        self.assertTrue(contrib.flush())
        self.assertEqual(contrib.drain_notes(), [
            {'schema': 'journal/1', 'event': 'SAASignalsFound', 'system': 'HERE', 'result': 'sent'}])
        self.assertEqual(contrib.drain_notes(), [])

        reply = io.BytesIO(b'FAIL: Schema Validation: x is not allowed')
        refused = urllib.error.HTTPError(EDDN_GATEWAY_URL, 400, 'Bad Request', {}, reply)
        contrib, _uploads = self._started(error=refused)
        reply.seek(0)
        contrib.on_journal_event(self._mapped())
        self.assertTrue(contrib.flush())
        note = contrib.drain_notes()[0]
        self.assertEqual(note['result'], 'http_400')
        self.assertIn('x is not allowed', note['detail'])

    def test_the_worker_writes_the_notes_to_the_session_log(self) -> None:
        contrib, _uploads = self._started()
        contrib.on_journal_event(self._mapped())
        self.assertTrue(contrib.flush())
        written = []
        worker = SimpleNamespace(eddn_contributor=contrib, state={}, record=lambda *args: written.append(args))
        note_eddn_uploads(worker)
        note_eddn_uploads(worker)
        self.assertEqual([(source, kind, payload['result']) for source, kind, payload in written],
                         [('system', 'eddn_upload', 'sent')])
        self.assertEqual(worker.state['eddn']['sent'], 2)  # Location and SAASignalsFound
        note_eddn_uploads(SimpleNamespace(eddn_contributor=None))

    def test_product_worker_apply_settings_toggles_eddn_live(self) -> None:
        uploads, transport = self._make_recording_transport()
        w = ProductWorker.__new__(ProductWorker)
        w._pending_settings_ops = queue.SimpleQueue()
        w._language = 'ko'
        w._initial_verbosity = 'normal'
        w._horizon_beacon_enabled = True
        w._proximity_audio_enabled = True
        w._seamless_post_jump_beacon = True
        w._post_jump_avoidance_enabled = True
        w._eddn_enabled = False
        w.controller = None
        w.provider = None
        w.horizon_beacon = None
        w.proximity_beacon = None
        w.collider_soundscape = None
        w.post_jump_avoidance = None
        w.state = {}
        w.eddn_contributor = EddnContributor(enabled=False, transport=transport)
        self.addCleanup(w.eddn_contributor.close)

        w.apply_settings(LauncherSettings(eddn_enabled=True))
        w._drain_pending_settings()
        self.assertTrue(w._eddn_enabled)
        self.assertTrue(w.eddn_contributor.enabled)
        self.assertTrue(w.state['eddn']['enabled'])

        w.apply_settings(LauncherSettings(eddn_enabled=False))
        w._drain_pending_settings()
        self.assertFalse(w._eddn_enabled)
        self.assertFalse(w.eddn_contributor.enabled)
        self.assertFalse(w.state['eddn']['enabled'])
        self.assertEqual(uploads, [])

    def test_poll_loop_guard_blocks_synthetic_native_ram_events(self) -> None:
        from pathlib import Path
        poll_src = (Path(__file__).resolve().parents[1] / 'src' / 'elite_access' / 'runtime' / 'poll_loop.py').read_text(encoding='utf-8')
        self.assertIn("getattr(origin, 'identity_method', None) != 'native_ram_hub'", poll_src)
        self.assertIn("getattr(origin, 'continuity_reason', None) != 'native_data_flow_hub'", poll_src)


if __name__ == '__main__':
    unittest.main()
