import hashlib
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

from elite_access.accessibility import AccessibilityEngine, CRITICAL, GUI_FOCUS, ROLES, NativeSourceContract
from elite_access.i18n import use_language
from elite_access.nvda import NvdaLibraryCandidate, NvdaTransport, NvdaUnavailable, has_nvda_queue_settlement
from elite_access.protocol import Observation


class AccessibilityTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(use_language('ko'))
        self.now = datetime(2026, 11, 3, 10, tzinfo=timezone.utc)
        self.seq = 0
        self.contract = NativeSourceContract("build", "verified-fixture-producer", "a" * 64, "b" * 64,
                                             frozenset({"control-to-localized-label"}))
        self.engine = AccessibilityEngine(now=lambda: self.now, trusted_native_sources=[self.contract])

    def obs(self, source="status", payload=None, kind="Status", **changes):
        self.seq += 1
        data = dict(build_id="build", session_id="run", seq=self.seq,
                    observed_at=self.now.isoformat(), source=source, kind=kind,
                    payload={"timestamp": self.now.isoformat(), "event": "Status", "Flags": 0} if payload is None else payload)
        data.update(changes)
        return Observation(**data)

    def status(self, **data):
        return self.obs(payload={"timestamp": self.now.isoformat(), "event": "Status", **data})

    def native(self, label="게임 시작", generation=1, **changes):
        state = dict(screen_id="main", control_id="start", role="button", label=label,
                     focused=True, selected=None, enabled=True, visible=True, position=1, count=3,
                     generation=generation, source="native", observed_at=self.now.isoformat())
        state.update(changes)
        proof = dict(producer_id=self.contract.producer_id, producer_sha256="a" * 64,
                     binding_contract_sha256="b" * 64, binding_id="control-to-localized-label",
                     build_id="build", session_id="run", source_kind="runtime-binding",
                     control_id=state["control_id"], control_owner="control-model", label_owner="localized-model",
                     generation=generation, label_sha256=hashlib.sha256(label.encode()).hexdigest())
        return self.obs("native", {"state": state, "provenance": proof}, "semantic_state")

    def test_status_unknown_missing_and_high_bits_do_not_warn(self):
        for data in ({}, {"Flags": 0}, {"Flags": 1 << 31}, {"Flags": 1 << 48}, {"Flags2": 1 << 40}):
            self.assertEqual(self.engine.consume(self.status(**data)), [])
        for bad in (-1, True, 2**64, "524288"):
            self.assertEqual(self.engine.consume(self.status(Flags=bad)), [])
            self.assertIn("invalid_payload", self.engine.last_rejection)

    def test_explicit_alert_bits_priority_duplicate_and_rearm(self):
        flags = (1 << 19) | (1 << 20) | (1 << 31)
        messages = self.engine.consume(self.status(Flags=flags))
        self.assertEqual([message.key for message in messages], ["status:overheating", "status:low_fuel"])
        self.assertEqual(messages[0].priority, CRITICAL)
        self.assertEqual(self.engine.consume(self.status(Flags=flags)), [])
        self.engine.consume(self.status(Flags=0))
        self.assertEqual(len(self.engine.consume(self.status(Flags=flags))), 2)

    def test_foot_warning_requires_on_foot_flag(self):
        self.assertEqual(self.engine.consume(self.status(Flags2=(1 << 6) | (1 << 7))), [])
        messages = self.engine.consume(self.status(Flags2=1 | (1 << 6) | (1 << 7)))
        self.assertEqual({m.key for m in messages}, {"status:low_oxygen", "status:low_health"})

    def test_gui_focus_describes_panel_not_selected_control(self):
        messages = self.engine.consume(self.status(Flags=0, GuiFocus=6))
        self.assertEqual([m.text for m in messages], ["Galaxy Map"])
        self.assertIsNone(self.engine.semantic_state)
        self.assertEqual(self.engine.consume(self.status(Flags=0, GuiFocus=99)), [])

    def test_no_stale_or_future_official_event(self):
        for delta in (-60, 5):
            timestamp = (self.now + timedelta(seconds=delta)).isoformat()
            self.assertEqual(self.engine.consume(self.obs(payload={"event": "Status", "timestamp": timestamp, "Flags": 1 << 20})), [])
        self.assertEqual(self.engine.consume(self.obs(payload={"event": "Status", "Flags": 1 << 20})), [])

    def test_sequence_session_build_and_clock_guards(self):
        first = self.status(Flags=0)
        self.engine.consume(first)
        self.assertEqual(self.engine.consume(first), [])
        self.assertEqual(self.engine.last_rejection, "sequence_not_increasing")
        self.assertEqual(self.engine.consume(self.obs(session_id="foreign")), [])
        self.assertEqual(self.engine.last_rejection, "session_changed")
        self.assertEqual(self.engine.consume(self.obs(build_id="other")), [])
        self.assertEqual(self.engine.last_rejection, "build_changed")
        self.assertEqual(self.engine.consume(self.obs(observed_at=(self.now - timedelta(seconds=1)).isoformat())), [])
        self.assertEqual(self.engine.last_rejection, "observation_time_reversed")

    def test_snapshot_expires_and_explicit_session_reset(self):
        self.engine.consume(self.status(Flags=0))
        self.assertIsNotNone(self.engine.status_snapshot())
        self.now += timedelta(seconds=6)
        self.assertIsNone(self.engine.status_snapshot())
        self.engine.reset_session("build", "new-run")
        self.assertIsNone(self.engine.status_snapshot())
        self.assertTrue(self.engine.consume(self.obs(session_id="new-run", payload={"event": "Status", "timestamp": self.now.isoformat(), "Flags": 1 << 20})))

    def test_snapshot_age_uses_game_timestamp_not_just_reader_time(self):
        self.engine.consume(self.obs(payload={"event": "Status", "Flags": 0,
            "timestamp": (self.now - timedelta(seconds=4)).isoformat()}))
        self.assertIsNotNone(self.engine.status_snapshot())
        self.now += timedelta(seconds=2)
        self.assertIsNone(self.engine.status_snapshot())

    def test_last_known_is_separate_from_current_and_keeps_original_time(self):
        event = self.status(Flags=1 << 24, Fuel={"FuelMain": 2.0})
        self.engine.consume(event)
        self.now += timedelta(seconds=125)
        self.assertIsNone(self.engine.status_snapshot())
        self.assertEqual(self.engine.status_availability(), "expired")
        previous = self.engine.last_known_status_snapshot()
        self.assertEqual(previous.freshness, "last_known")
        self.assertEqual(previous.age_seconds, 125)
        self.assertEqual(previous.source_timestamp, event.payload["timestamp"])
        self.assertEqual(previous.observed_at, event.observed_at)
        self.assertEqual((previous.build_id, previous.session_id), ("build", "run"))
        previous.payload["Fuel"]["FuelMain"] = 999
        self.assertEqual(self.engine.last_known_status_snapshot().payload["Fuel"]["FuelMain"], 2.0)
        self.assertIsNone(self.engine.status_snapshot())

    def test_last_known_age_includes_game_timestamp_age_at_reception(self):
        stamp = (self.now - timedelta(seconds=4)).isoformat()
        self.engine.consume(self.obs(payload={"timestamp": stamp, "event": "Status", "Flags": 0}))
        self.now += timedelta(seconds=10)
        self.assertEqual(self.engine.last_known_status_snapshot().age_seconds, 14)
        self.assertEqual(self.engine.last_known_status_snapshot().payload["timestamp"], stamp)

    def test_old_or_nonofficial_snapshot_never_seeds_last_known(self):
        stale = (self.now - timedelta(seconds=30)).isoformat()
        self.engine.consume(self.obs(payload={"timestamp": stale, "event": "Status", "Flags": 1 << 20}))
        self.assertIsNone(self.engine.last_known_status_snapshot())
        for source in ("visual", "fixture", "system", "input"):
            self.engine.consume(self.obs(source, {"timestamp": self.now.isoformat(), "event": "Status", "Flags": 1 << 20}))
            self.assertIsNone(self.engine.last_known_status_snapshot())

    def test_rejected_old_update_does_not_replace_last_known_or_create_warning(self):
        accepted = self.status(Flags=1 << 24, Fuel={"FuelMain": 2.0})
        self.engine.consume(accepted)
        self.now += timedelta(seconds=120)
        stale = {"event": "Status", "timestamp": accepted.payload["timestamp"], "Flags": 1 << 20}
        self.assertEqual(self.engine.consume(self.obs(payload=stale)), [])
        self.assertEqual(self.engine.last_rejection, "official_event_stale_or_future")
        self.assertEqual(self.engine.last_known_status_snapshot().payload["Flags"], 1 << 24)

    def test_session_end_and_reset_discard_all_status_history(self):
        self.engine.consume(self.status(Flags=1 << 20))
        self.engine.consume(self.native())
        self.engine.end_session()
        self.assertFalse(self.engine.session_active)
        self.assertIsNone(self.engine.status_snapshot())
        self.assertIsNone(self.engine.last_known_status_snapshot())
        self.assertIsNone(self.engine.semantic_state)
        self.assertEqual(self.engine.consume(self.status(Flags=1 << 20)), [])
        self.assertEqual(self.engine.last_rejection, "session_ended")
        self.engine.reset_session("build", "next-run")
        self.assertTrue(self.engine.session_active)
        self.assertIsNone(self.engine.last_known_status_snapshot())
        self.assertTrue(self.engine.consume(self.obs(session_id="next-run", payload={
            "event": "Status", "timestamp": self.now.isoformat(), "Flags": 1 << 20})))

    def test_fresh_shutdown_ends_cache_but_stale_shutdown_does_not(self):
        self.engine.consume(self.status(Flags=0))
        stale = (self.now - timedelta(seconds=60)).isoformat()
        self.engine.consume(self.obs("journal", {"event": "Shutdown", "timestamp": stale}, "Shutdown"))
        self.assertTrue(self.engine.session_active)
        self.assertIsNotNone(self.engine.last_known_status_snapshot())
        self.engine.consume(self.obs("journal", {"event": "Shutdown", "timestamp": self.now.isoformat()}, "Shutdown"))
        self.assertFalse(self.engine.session_active)
        self.assertIsNone(self.engine.last_known_status_snapshot())

    def test_visual_fixture_and_arbitrary_native_claim_cannot_speak(self):
        for source in ("visual", "fixture", "system", "input"):
            self.assertEqual(self.engine.consume(self.obs(source, {"verified": True, "label": "test"})), [])
        untrusted = AccessibilityEngine(now=lambda: self.now)
        self.assertEqual(untrusted.consume(self.native()), [])
        self.assertEqual(untrusted.last_rejection, "native_producer_not_enrolled")

    def test_native_binding_owner_evidence_and_duplicate(self):
        first = self.native()
        messages = self.engine.consume(first)
        self.assertEqual(len(messages), 1)
        self.assertIn("게임 시작", messages[0].text)
        self.assertEqual(self.engine.consume(self.native()), [])
        missing_owner = self.native()
        del missing_owner.payload["provenance"]["label_owner"]
        self.assertEqual(self.engine.consume(missing_owner), [])
        altered = self.native()
        altered.payload["state"]["label"] = "another item"
        self.assertEqual(self.engine.consume(altered), [])
        self.assertEqual(self.engine.last_rejection, "native_label_proof_mismatch")

    def test_native_generation_exit_and_reentry(self):
        self.engine.consume(self.native(generation=4))
        self.assertEqual(self.engine.consume(self.native(generation=3)), [])
        self.assertEqual(self.engine.last_rejection, "native_generation_stale")
        exit_obs = self.native(generation=4, visible=False, focused=False).to_dict()
        exit_obs["kind"] = "semantic_exit"
        self.engine.consume(exit_obs)
        self.assertIsNone(self.engine.semantic_state)
        self.assertEqual(self.engine.consume(self.native(generation=4)), [])
        self.assertEqual(self.engine.last_rejection, "native_generation_already_closed")
        self.assertEqual(len(self.engine.consume(self.native(generation=5))), 1)
        self.now += timedelta(seconds=6)
        self.assertIsNone(self.engine.semantic_state)

    def test_native_wrong_binding_artifact_cannot_open_speech(self):
        altered = self.native()
        altered.payload["provenance"]["binding_contract_sha256"] = "c" * 64
        altered.payload["verified"] = True
        self.assertEqual(self.engine.consume(altered), [])
        self.assertEqual(self.engine.last_rejection, "native_provenance_mismatch")

    def test_replay_has_explicit_nonlive_messages(self):
        engine = AccessibilityEngine(live=False, now=lambda: self.now + timedelta(days=1))
        messages = engine.consume(self.status(Flags=1 << 19))
        self.assertEqual(len(messages), 1)
        self.assertFalse(messages[0].live_eligible)

    def test_journal_new_event_and_duplicate(self):
        payload = {"timestamp": self.now.isoformat(), "event": "FSDJump", "StarSystem": "Sol"}
        messages = self.engine.consume(self.obs("journal", payload, "FSDJump"))
        self.assertEqual(messages[0].text, "Sol에 도착했습니다")
        self.engine.consume(self.obs("journal", {"timestamp": self.now.isoformat(), "event": "Music"}, "Music"))
        self.assertEqual(self.engine.consume(self.obs("journal", payload, "FSDJump")), [])
        old = dict(payload, timestamp=(self.now - timedelta(minutes=5)).isoformat())
        self.assertEqual(self.engine.consume(self.obs("journal", old, "FSDJump")), [])

    def test_stale_loadgame_does_not_wipe_newer_status_balance(self):
        # Status.json reports newer balance at T=0; older LoadGame (T=-1s) must not wipe it.
        status_ts = self.now
        stale_lg_ts = self.now - timedelta(seconds=1)
        self.engine.consume(self.status(Flags=(1 << 24) | 1, Balance=39798))
        self.assertEqual(self.engine.read_state("commander.balance").value, 39798.0)

        self.engine.consume(self.obs("journal", {
            "event": "LoadGame", "timestamp": stale_lg_ts.isoformat(),
            "Ship": "SideWinder", "Credits": 21127,
        }, "LoadGame"))
        bal = self.engine.read_state("commander.balance")
        self.assertEqual(bal.status, "current")
        self.assertEqual(bal.value, 39798.0)

        # A newer LoadGame (T=+10s) supersedes the older Status.json balance cleanly.
        self.now = status_ts + timedelta(seconds=10)
        self.engine.consume(self.obs("journal", {
            "event": "LoadGame", "timestamp": self.now.isoformat(),
            "Ship": "SideWinder", "Credits": 50000,
        }, "LoadGame"))
        bal2 = self.engine.read_state("commander.balance")
        self.assertEqual(bal2.status, "current")
        self.assertEqual(bal2.value, 50000.0)

    def test_status_availability_avoids_deepcopy(self):
        import copy
        from unittest.mock import patch

        self.assertEqual(self.engine.status_availability(), "unavailable")
        self.engine.consume(self.status(Flags=1 << 24, Fuel={"FuelMain": 2.0}))
        with patch.object(copy, "deepcopy", side_effect=AssertionError("status_availability must not deepcopy")):
            self.assertEqual(self.engine.status_availability(), "current")
            self.now += timedelta(seconds=6)
            self.assertEqual(self.engine.status_availability(), "expired")

    def test_consume_official_reuses_origin_canonical_digest(self):
        import json
        from unittest.mock import patch
        from elite_access import accessibility as acc_mod, state_catalog as sc_mod
        from elite_access.official_data import OfficialOrigin, OfficialSample

        run_id = "1" * 32
        self.engine.bind_official_reader("status", run_id)
        self.engine.bind_official_reader("journal", run_id)
        ts = self.now.isoformat().replace("+00:00", "Z")
        status_payload = {"event": "Status", "timestamp": ts, "Flags": 1 << 24}
        status_raw = json.dumps(status_payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        status_sha = hashlib.sha256(status_raw).hexdigest()
        status_origin = OfficialOrigin(
            source="status", reader_run_id=run_id, path="C:\\fake\\Status.json",
            device_id="0x1", file_id="0x2", identity_method="os.fstat.st_dev_st_ino",
            continuity_epoch=1, continuity_reason="initial", start_offset=0, end_offset=len(status_raw),
            raw_sha256=status_sha, canonical_payload_sha256=status_sha,
            read_started_monotonic_ns=10, read_completed_monotonic_ns=20,
            read_completed_at=ts, revision=1,
        )
        status_sample = OfficialSample(status_payload, status_origin)
        journal_payload = {"event": "FSDJump", "timestamp": ts, "StarSystem": "Sol"}
        journal_raw = json.dumps(journal_payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        journal_sha = hashlib.sha256(journal_raw).hexdigest()
        journal_origin = OfficialOrigin(
            source="journal", reader_run_id=run_id, path="C:\\fake\\Journal.log",
            device_id="0x1", file_id="0x3", identity_method="os.fstat.st_dev_st_ino",
            continuity_epoch=1, continuity_reason="initial", start_offset=0, end_offset=len(journal_raw),
            raw_sha256=journal_sha, canonical_payload_sha256=journal_sha,
            read_started_monotonic_ns=30, read_completed_monotonic_ns=40,
            read_completed_at=ts, revision=1,
        )
        journal_sample = OfficialSample(journal_payload, journal_origin)

        with patch.object(acc_mod, "_canonical_digest", side_effect=AssertionError("should reuse origin sha256")), \
                patch.object(sc_mod, "_canonical_digest", side_effect=AssertionError("should reuse origin sha256")):
            self.engine.consume_official(self.obs("status", status_payload, "Status"), status_sample)
            self.assertEqual(self.engine.read_state("context.vehicle").value, "ship")
            msgs = self.engine.consume_official(self.obs("journal", journal_payload, "FSDJump"), journal_sample)
            self.assertEqual([m.text for m in msgs], ["Sol에 도착했습니다"])

    def test_mission_completed_includes_reward_in_single_message(self):
        payload = {
            "timestamp": self.now.isoformat(), "event": "MissionCompleted",
            "MissionID": 7, "LocalisedName": "Data Run", "Reward": 25000,
        }
        msgs = self.engine.consume(self.obs("journal", payload, "MissionCompleted"))
        self.assertEqual([m.text for m in msgs], ["미션 완료, Data Run, 보상 25,000 크레딧"])

    def test_mission_failed_announces_warning_and_falls_back_to_active_mission_name(self):
        from elite_access.accessibility import WARNING

        self.engine.consume(self.obs("journal", {
            "timestamp": self.now.isoformat(), "event": "MissionAccepted",
            "MissionID": 99, "LocalisedName": "Courier Run",
        }, "MissionAccepted"))
        self.now += timedelta(seconds=1)
        msgs_ko = self.engine.consume(self.obs("journal", {
            "timestamp": self.now.isoformat(), "event": "MissionFailed",
            "MissionID": 99, "Name": "$Mission_Courier_name;",
        }, "MissionFailed"))
        self.assertEqual([m.text for m in msgs_ko], ["미션 실패, Courier Run"])
        self.assertEqual(msgs_ko[0].priority, WARNING)
        self.assertEqual(msgs_ko[0].key, "journal:MissionFailed")

        with use_language("en"):
            self.now += timedelta(seconds=1)
            msgs_en = self.engine.consume(self.obs("journal", {
                "timestamp": self.now.isoformat(), "event": "MissionFailed",
                "MissionID": 100, "LocalisedName": "Data Delivery",
            }, "MissionFailed"))
            self.assertEqual([m.text for m in msgs_en], ["Mission failed, Data Delivery"])
            self.assertEqual(msgs_en[0].priority, WARNING)

    def test_transient_status_invalidation_does_not_repeat_unchanged_gui_focus(self):
        # First valid Status sets GuiFocus=0 ("패널 포커스 없음").
        msgs = self.engine.consume(self.status(Flags=1 << 24, GuiFocus=0))
        self.assertEqual([m.text for m in msgs], ["패널 포커스 없음"])

        # Transient 0-byte Status.json invalidation clears live status, but next valid
        # Status with unchanged GuiFocus=0 must NOT re-announce "패널 포커스 없음".
        self.engine.invalidate_official_source("status", "invalid_status_snapshot")
        self.now += timedelta(seconds=1)
        msgs = self.engine.consume(self.status(Flags=1 << 24, GuiFocus=0))
        self.assertEqual(msgs, [])

        # A real panel change after invalidation must still be announced.
        self.engine.invalidate_official_source("status", "invalid_status_snapshot")
        self.now += timedelta(seconds=1)
        msgs = self.engine.consume(self.status(Flags=1 << 24, GuiFocus=1))
        self.assertEqual([m.text for m in msgs], ["Internal Panel"])

        # Same GuiFocus=1 after another invalidation stays silent.
        self.engine.invalidate_official_source("status", "invalid_status_snapshot")
        self.now += timedelta(seconds=1)
        msgs = self.engine.consume(self.status(Flags=1 << 24, GuiFocus=1))
        self.assertEqual(msgs, [])

        # LoadGame resets session GUI memory so fresh GuiFocus is announced again.
        self.now += timedelta(seconds=1)
        self.engine.consume(self.obs("journal", {
            "event": "LoadGame", "timestamp": self.now.isoformat(), "Ship": "SideWinder",
        }, "LoadGame"))
        self.now += timedelta(seconds=1)
        msgs = self.engine.consume(self.status(Flags=1 << 24, GuiFocus=1))
        self.assertEqual([m.text for m in msgs], ["Internal Panel"])

    def test_transient_status_invalidation_does_not_repeat_active_danger_alert_ko_en(self):
        for lang, danger_text in (("ko", "위험 상태입니다"), ("en", "In danger")):
            with self.subTest(lang=lang), use_language(lang):
                now = [self.now]
                engine = AccessibilityEngine(now=lambda: now[0])
                seq = 0

                def _status(flags: int):
                    nonlocal seq
                    seq += 1
                    return Observation(
                        "build", "run", seq, now[0].isoformat(), "status", "Status",
                        {"event": "Status", "timestamp": now[0].isoformat(), "Flags": flags, "GuiFocus": 0},
                    )

                msgs = engine.consume(_status((1 << 24) | (1 << 22)))
                self.assertIn(danger_text, [m.text for m in msgs])

                # Transient Status.json invalidation must not re-announce unchanged InDanger.
                engine.invalidate_official_source("status", "invalid_status_snapshot")
                now[0] += timedelta(seconds=1)
                msgs = engine.consume(_status((1 << 24) | (1 << 22)))
                self.assertNotIn(danger_text, [m.text for m in msgs])

                # Genuine clear followed by re-entry announces again.
                now[0] += timedelta(seconds=1)
                engine.consume(_status(1 << 24))
                now[0] += timedelta(seconds=1)
                msgs = engine.consume(_status((1 << 24) | (1 << 22)))
                self.assertIn(danger_text, [m.text for m in msgs])

    def test_official_clock_offset_accepts_skewed_live_events_and_rejects_excessive_future(self):
        for lang, ext_label in (("ko", "External Panel"), ("en", "External Panel")):
            with self.subTest(lang=lang), use_language(lang):
                now = [self.now]
                offset = [3.5]  # Local PC clock 3.5s behind Frontier UTC.
                engine = AccessibilityEngine(
                    now=lambda: now[0],
                    official_clock_offset=lambda: offset[0],
                )
                frontier_ts = (now[0] + timedelta(seconds=3.5)).isoformat()
                obs_status = Observation(
                    "build", "run", 1, now[0].isoformat(), "status", "Status",
                    {"event": "Status", "timestamp": frontier_ts, "Flags": 1 << 24, "GuiFocus": 2},
                )
                msgs = engine.consume(obs_status)
                self.assertIsNone(engine.last_rejection)
                self.assertEqual([m.text for m in msgs], [ext_label])
                gui_entry = engine.read_state("navigation.gui_focus")
                self.assertEqual(gui_entry.status, "current")
                self.assertEqual(gui_entry.value, 2)
                # Raw Frontier timestamp is preserved without mutation.
                self.assertEqual(gui_entry.source_timestamp, frontier_ts)

                # Events genuinely far in the future beyond offset + 2s are still rejected.
                bad_ts = (now[0] + timedelta(seconds=10.0)).isoformat()
                obs_future = Observation(
                    "build", "run", 2, now[0].isoformat(), "status", "Status",
                    {"event": "Status", "timestamp": bad_ts, "Flags": 1 << 24, "GuiFocus": 1},
                )
                self.assertEqual(engine.consume(obs_future), [])
                self.assertEqual(engine.last_rejection, "official_event_stale_or_future")

    def test_docked_gui_focus_zero_suppresses_no_panel_focus_while_undocked_keeps_it_ko_en(self):
        cases = (
            ("ko", "패널 포커스 없음", "Internal Panel", "Starport Services"),
            ("en", "No panel focus", "Internal Panel", "Starport Services"),
        )
        for lang, no_panel, internal, services in cases:
            with self.subTest(lang=lang), use_language(lang):
                engine = AccessibilityEngine(now=lambda: self.now)
                seq = 0

                def _st(flags: int, gui: int):
                    nonlocal seq
                    seq += 1
                    self.now += timedelta(seconds=1)
                    return engine.consume(Observation(
                        build_id="build", session_id="run", seq=seq,
                        observed_at=self.now.isoformat(), source="status", kind="Status",
                        payload={"timestamp": self.now.isoformat(), "event": "Status", "Flags": flags, "GuiFocus": gui},
                    ))

                docked_flags = (1 << 24) | 1
                flight_flags = 1 << 24

                # 1. Initial docked load (GuiFocus=0 is Station Menu) -> silent.
                self.assertEqual([m.text for m in _st(docked_flags, 0)], [])
                # 2. Docked open Internal Panel -> speaks panel name; close back to Station Menu -> silent.
                self.assertEqual([m.text for m in _st(docked_flags, 1)], [internal])
                self.assertEqual([m.text for m in _st(docked_flags, 0)], [])
                # 3. Docked open Starport Services -> speaks service; Backspace back to Station Menu -> silent.
                self.assertEqual([m.text for m in _st(docked_flags, 5)], [services])
                self.assertEqual([m.text for m in _st(docked_flags, 0)], [])
                # 4. Undock keeps GuiFocus=0 silent; opening & closing panel in flight still speaks No panel focus.
                self.assertEqual([m.text for m in _st(flight_flags, 0)], [])
                self.assertEqual([m.text for m in _st(flight_flags, 1)], [internal])
                self.assertEqual([m.text for m in _st(flight_flags, 0)], [no_panel])

    def test_docking_denied_speaks_plain_reason_in_ko_and_en(self):
        msgs_ko = self.engine.consume(self.obs("journal", {
            "timestamp": self.now.isoformat(), "event": "DockingDenied", "Reason": "Distance",
        }, "DockingDenied"))
        self.assertEqual([m.text for m in msgs_ko], ["도킹 거부, 거리가 너무 멂, 7.5km 이내로 접근"])

        self.now += timedelta(seconds=1)
        msgs_ko_fighter = self.engine.consume(self.obs("journal", {
            "timestamp": self.now.isoformat(), "event": "DockingDenied", "Reason": "ActiveFighter",
        }, "DockingDenied"))
        self.assertEqual([m.text for m in msgs_ko_fighter], ["도킹 거부, 함재기 미회수"])

        self.now += timedelta(seconds=1)
        msgs_ko_none = self.engine.consume(self.obs("journal", {
            "timestamp": self.now.isoformat(), "event": "DockingDenied",
        }, "DockingDenied"))
        self.assertEqual([m.text for m in msgs_ko_none], ["도킹 거부"])

        with use_language("en"):
            self.now += timedelta(seconds=1)
            msgs_en = self.engine.consume(self.obs("journal", {
                "timestamp": self.now.isoformat(), "event": "DockingDenied", "Reason": "NoSpace",
            }, "DockingDenied"))
            self.assertEqual([m.text for m in msgs_en], ["Docking denied, no free landing pad"])

            self.now += timedelta(seconds=1)
            msgs_en_fighter = self.engine.consume(self.obs("journal", {
                "timestamp": self.now.isoformat(), "event": "DockingDenied", "Reason": "ActiveFighter",
            }, "DockingDenied"))
            self.assertEqual([m.text for m in msgs_en_fighter], ["Docking denied, your fighter is still deployed"])

            # An unlisted code is still spoken, and "NoReason" adds nothing.
            for code, expected in (("BrandNewCode", "Docking denied, BrandNewCode"), ("NoReason", "Docking denied")):
                self.now += timedelta(seconds=1)
                msgs = self.engine.consume(self.obs("journal", {
                    "timestamp": self.now.isoformat(), "event": "DockingDenied", "Reason": code,
                }, "DockingDenied"))
                self.assertEqual([m.text for m in msgs], [expected])

            self.now += timedelta(seconds=1)
            msgs_en_none = self.engine.consume(self.obs("journal", {
                "timestamp": self.now.isoformat(), "event": "DockingDenied",
            }, "DockingDenied"))
            self.assertEqual([m.text for m in msgs_en_none], ["Docking denied"])

    def test_english_parity_for_status_journal_gui_focus_and_native(self):
        with use_language("en"):
            self.assertEqual(GUI_FOCUS[8], "Orrery")
            self.assertEqual(GUI_FOCUS[11], "Codex")
            self.assertEqual(ROLES["button"], "button")

            msgs_gui = self.engine.consume(self.status(Flags=(1 << 24) | (1 << 20), GuiFocus=11))
            texts = [m.text for m in msgs_gui]
            self.assertIn("Overheating", texts)
            self.assertIn("Codex", texts)

            self.now += timedelta(seconds=1)
            msgs_foot = self.engine.consume(self.status(Flags=0, Flags2=1 | (1 << 6)))
            self.assertIn("Low oxygen", [m.text for m in msgs_foot])

            self.now += timedelta(seconds=1)
            self.assertEqual(
                [m.text for m in self.engine.consume(self.obs("journal", {
                    "timestamp": self.now.isoformat(), "event": "Docked", "StationName": "Coelho Station",
                }, "Docked"))],
                ["Docked at Coelho Station"],
            )
            self.now += timedelta(seconds=1)
            self.assertEqual(
                [m.text for m in self.engine.consume(self.obs("journal", {
                    "timestamp": self.now.isoformat(), "event": "DockingGranted", "LandingPad": 16,
                }, "DockingGranted"))],
                ["Docking granted, landing pad 16"],
            )
            self.now += timedelta(seconds=1)
            self.assertEqual(
                [m.text for m in self.engine.consume(self.obs("journal", {
                    "timestamp": self.now.isoformat(), "event": "FSDJump", "StarSystem": "Sol",
                }, "FSDJump"))],
                ["Arrived in Sol"],
            )
            self.now += timedelta(seconds=1)
            self.assertEqual(
                [m.text for m in self.engine.consume(self.obs("journal", {
                    "timestamp": self.now.isoformat(), "event": "MissionCompleted",
                    "MissionID": 8, "LocalisedName": "Data Run", "Reward": 25000,
                }, "MissionCompleted"))],
                ["Mission completed, Data Run, reward 25,000 credits"],
            )

            msgs_native = self.engine.consume(self.native(label="Continue", selected=True, enabled=False))
            self.assertEqual([m.text for m in msgs_native], ["Continue, button, selected, unavailable, 1 of 3"])


class NvdaTransportTests(unittest.TestCase):
    def setUp(self):
        self.library = Mock()
        for name in ("nvdaController_testIfRunning", "nvdaController_speakText", "nvdaController_brailleMessage", "nvdaController_cancelSpeech"):
            getattr(self.library, name).return_value = 0
        self.transport = NvdaTransport()
        self.transport._library = self.library

    def test_available_is_silent_and_default_speech_does_not_cancel(self):
        self.assertTrue(self.transport.available())
        self.library.nvdaController_speakText.assert_not_called()
        self.library.nvdaController_brailleMessage.assert_not_called()
        self.transport.speak("테스트")
        self.library.nvdaController_cancelSpeech.assert_not_called()
        self.library.nvdaController_speakText.assert_called_once_with("테스트")

    def test_failure_does_not_claim_speech_success(self):
        self.library.nvdaController_testIfRunning.return_value = 1722
        self.assertFalse(self.transport.available())
        with self.assertRaises(NvdaUnavailable):
            self.transport.speak("테스트")
        self.library.nvdaController_speakText.assert_not_called()

    def test_braille_is_separate_and_rejects_invalid_text(self):
        self.transport.braille("점자")
        self.library.nvdaController_brailleMessage.assert_called_once_with("점자")
        self.library.nvdaController_speakText.assert_not_called()
        with self.assertRaises(ValueError):
            self.transport.speak("invalid\0text")

    def test_only_exact_signed_nv_access_x64_candidate_is_trusted(self):
        def candidate(machine="AMD64", status="Valid", publisher="CN=NV Access Limited, O=NV Access Limited"):
            return NvdaLibraryCandidate("example.dll", "a" * 64, machine, status, publisher)
        self.assertTrue(candidate().trusted)
        self.assertFalse(candidate(machine="0x014c").trusted)
        self.assertFalse(candidate(status="NotSigned").trusted)
        self.assertFalse(candidate(publisher="CN=Other NV Access Limited").trusted)

    def marked_library(self, *, code=0, marks=('start', 'end'), release=0, rpc_error=False):
        import xml.etree.ElementTree as ET
        self.callback = None
        self.spoken_xml = None
        def register(callback):
            if callback is None:
                if release == 0:
                    self.callback = None
                return release
            self.callback = callback
            return 0
        def speak(ssml, symbol_level, priority, asynchronous):
            self.spoken_xml = ET.fromstring(ssml)
            self.ssml_arguments = symbol_level, priority, asynchronous
            names = [node.attrib['name'] for node in self.spoken_xml if node.tag == 'mark']
            for name in marks:
                self.callback(names[0 if name == 'start' else 1])
            if rpc_error:
                raise OSError('invented RPC failure')
            return code
        self.library.nvdaController_setOnSsmlMarkReachedCallback.side_effect = register
        self.library.nvdaController_speakSsml.side_effect = speak

    def test_sync_ssml_marks_escape_text_and_do_not_claim_user_heard(self):
        self.marked_library()
        started = Mock()
        text = '<mark name="injected"/> & 상태'
        result = self.transport.speak_ssml(text, token='fixture_1', on_started=started, priority=2)
        self.assertEqual(result['outcome'], 'completed')
        self.assertTrue(result['sync_returned'])
        self.assertTrue(result['callback_released'])
        self.assertIsNone(result['user_heard'])
        self.assertEqual(''.join(self.spoken_xml.itertext()), text)
        self.assertEqual([node.attrib['name'] for node in self.spoken_xml], ['start-fixture_1', 'end-fixture_1'])
        self.assertEqual(self.ssml_arguments, (-1, 2, False))
        started.assert_called_once_with()
        self.assertIsNone(self.callback)
        self.library.nvdaController_speakText.assert_not_called()
        self.library.nvdaController_cancelSpeech.assert_not_called()

    def test_sync_cancel_return_requires_observed_start(self):
        self.marked_library(code=1223, marks=('start',))
        result = self.transport.speak_ssml('취소', token='cancel', on_started=lambda: None)
        self.assertEqual(result['outcome'], 'cancelled')
        self.assertFalse(result['end_mark_received'])
        self.marked_library(code=1223, marks=())
        result = self.transport.speak_ssml('접수 미확인', token='missing', on_started=lambda: None)
        self.assertEqual(result['outcome'], 'unverified')
        self.assertTrue(result['client_rpc_cleanup_verified'])
        self.assertEqual(result['completion_uncertainty'], 'cancel_may_precede_queued_speech')
        self.assertIsNone(result['completion_basis'])

    def test_unstarted_cancel_waits_for_same_peer_silent_mark(self):
        peer = {'pid': 123, 'path': 'nvda.exe', 'creation': 456}
        self.transport._speech_peer = Mock(return_value=peer)
        self.marked_library(code=1223, marks=())
        cancelled = self.library.nvdaController_speakSsml.side_effect
        self.marked_library(marks=('start',))
        calls = iter((cancelled, self.library.nvdaController_speakSsml.side_effect))
        self.library.nvdaController_speakSsml.side_effect = lambda *args: next(calls)(*args)

        started = Mock()
        result = self.transport.speak_ssml('Continue', token='original', on_started=started, priority=2)

        self.assertEqual(result['outcome'], 'cancelled')
        self.assertEqual(result['status_code'], 1223)
        self.assertFalse(result['start_mark_received'])
        self.assertEqual(result['completion_basis'], 'ordered_silent_ssml')
        self.assertTrue(has_nvda_queue_settlement(result, 'original'))
        self.assertFalse(has_nvda_queue_settlement(result, 'another'))
        self.assertTrue(result['queue_settlement']['start_mark_received'])
        self.assertEqual(result['queue_settlement']['nvda_peer'], peer)
        self.assertEqual(self.ssml_arguments, (-1, 0, False))
        self.assertEqual(''.join(self.spoken_xml.itertext()), '')
        self.assertEqual(self.spoken_xml.find('break').get('time'), '40ms')
        self.assertEqual(self.spoken_xml[0].get('name'), 'start-' + result['queue_settlement']['token'])
        started.assert_not_called()
        self.library.nvdaController_cancelSpeech.assert_not_called()

    def test_unstarted_cancel_stays_unverified_after_unmarked_or_foreign_probe(self):
        peer = {'pid': 123, 'path': 'nvda.exe', 'creation': 456}
        for marks, last_peer in (((), peer), (('start',), {**peer, 'creation': 457})):
            with self.subTest(marks=marks, last_peer=last_peer):
                self.transport._speech_peer = Mock(side_effect=[peer, peer, peer, last_peer])
                self.marked_library(code=1223, marks=())
                cancelled = self.library.nvdaController_speakSsml.side_effect
                self.marked_library(marks=marks)
                calls = iter((cancelled, self.library.nvdaController_speakSsml.side_effect))
                self.library.nvdaController_speakSsml.side_effect = lambda *args: next(calls)(*args)

                result = self.transport.speak_ssml('Continue', token='original', on_started=Mock())
                self.assertEqual(result['outcome'], 'unverified')
                self.assertEqual(result['completion_uncertainty'], 'cancel_may_precede_queued_speech')
                self.assertEqual(result['queue_settlement']['status_code'], 0)
                self.assertIsNone(result['completion_basis'])
        self.library.nvdaController_cancelSpeech.assert_not_called()

    def test_duplicate_or_reversed_marks_are_unverified(self):
        for marks in (('end', 'start'), ('start', 'start', 'end')):
            with self.subTest(marks=marks):
                self.marked_library(marks=marks)
                result = self.transport.speak_ssml('문구', token='marks', on_started=lambda: None)
                self.assertEqual(result['outcome'], 'unverified')
                self.assertTrue(result['callback_released'])
                self.assertFalse(result['client_rpc_cleanup_verified'])

    def test_sync_success_without_any_mark_cleans_rpc_without_claiming_start_or_hearing(self):
        self.marked_library(marks=(), code=0)
        started = Mock()
        result = self.transport.speak_ssml('짧은 문구', token='no_marks', on_started=started)
        self.assertEqual(result['outcome'], 'completed')
        self.assertEqual(result['completion_basis'], 'synchronous_api_success')
        self.assertTrue(result['client_rpc_cleanup_verified'])
        self.assertTrue(result['callback_released'])
        self.assertFalse(result['start_mark_received'])
        self.assertFalse(result['end_mark_received'])
        self.assertIsNone(result['user_heard'])
        started.assert_not_called()
        self.library.nvdaController_cancelSpeech.assert_not_called()

    def test_unmarked_generic_rpc_status_does_not_become_verified_cleanup(self):
        for code in (5, 87, 1722):
            with self.subTest(code=code):
                self.marked_library(marks=(), code=code)
                result = self.transport.speak_ssml('문구', token='failed_rpc', on_started=Mock())
                self.assertEqual(result['outcome'], 'unverified')
                self.assertTrue(result['sync_returned'])
                self.assertFalse(result['client_rpc_cleanup_verified'])
                self.assertIsNone(result['completion_basis'])

    def test_sync_success_can_precede_trailing_mark_on_nvda_event_queue(self):
        # Reproduces the observed result and the source ordering: the synth
        # done action can enqueue None before the main-loop final-index action
        # enqueues the trailing mark. The former returns API SUCCESS.
        self.marked_library(marks=('start',), code=0)
        result = self.transport.speak_ssml('완료', token='trailing_mark', on_started=lambda: None)
        self.assertEqual(result['outcome'], 'completed')
        self.assertEqual(result['completion_basis'], 'synchronous_api_success')
        self.assertTrue(result['start_mark_received'])
        self.assertFalse(result['end_mark_received'])
        self.assertTrue(result['callback_released'])
        self.assertIsNone(result['user_heard'])

    def test_sync_rpc_or_callback_failure_never_claims_completion(self):
        self.marked_library(marks=('start',), rpc_error=True)
        result = self.transport.speak_ssml('문구', token='rpc', on_started=lambda: None)
        self.assertEqual(result['outcome'], 'unverified')
        self.assertFalse(result['sync_returned'])
        self.assertTrue(result['callback_released'])
        self.marked_library()
        def fail():
            raise RuntimeError('invented callback error')
        result = self.transport.speak_ssml('문구', token='callback', on_started=fail)
        self.assertEqual(result['outcome'], 'unverified')
        self.assertEqual(result['callback_error'], 'RuntimeError')

    def test_callback_pointer_is_exclusive_across_transport_instances(self):
        self.marked_library()
        other = NvdaTransport()
        other._library = self.library
        nested = []
        result = self.transport.speak_ssml('첫 문구', token='outer', on_started=lambda: nested.append(
            other.speak_ssml('둘째 문구', token='inner', on_started=lambda: None)))
        self.assertEqual(result['outcome'], 'completed')
        self.assertEqual(nested[0]['outcome'], 'not_submitted')
        self.assertEqual(nested[0]['error_type'], 'ssml_callback_in_use')
        self.assertEqual(self.library.nvdaController_speakSsml.call_count, 1)

    def test_failed_callback_release_retains_function_and_blocks_new_registration(self):
        import threading
        from unittest.mock import patch
        from elite_access import nvda
        gate, retained = threading.Lock(), []
        with patch.object(nvda, '_SSML_CALLBACK_GATE', gate), patch.object(nvda, '_RETAINED_SSML_CALLBACKS', retained):
            self.marked_library(release=5)
            result = self.transport.speak_ssml('문구', token='retained', on_started=lambda: None)
            self.assertEqual(result['outcome'], 'unverified')
            self.assertFalse(result['callback_released'])
            self.assertTrue(gate.locked())
            self.assertEqual(len(retained), 1)
            self.assertIs(retained[0][0], self.library)
            self.assertIs(retained[0][1], self.callback)
            blocked = self.transport.speak_ssml('다음', token='next', on_started=lambda: None)
            self.assertEqual(blocked['outcome'], 'not_submitted')
            self.assertEqual(self.library.nvdaController_speakSsml.call_count, 1)

    def test_no_sync_export_has_no_legacy_speech_fallback(self):
        from types import SimpleNamespace
        self.transport._library = SimpleNamespace(nvdaController_testIfRunning=lambda: 0)
        result = self.transport.speak_ssml('문구', token='missing_api', on_started=lambda: None)
        self.assertEqual(result['outcome'], 'not_submitted')
        self.assertFalse(result['submitted'])
        self.library.nvdaController_speakText.assert_not_called()

    def test_sync_invalid_xml_text_or_token_is_rejected_before_loading(self):
        self.transport._load = Mock(side_effect=AssertionError('must not load'))
        for text, token in (('bad\x01', 'valid'), ('bad\ud800', 'valid'), ('ok', '"/>')):
            with self.subTest(text=repr(text), token=token):
                with self.assertRaises(ValueError):
                    self.transport.speak_ssml(text, token=token, on_started=lambda: None)
        self.transport._load.assert_not_called()

    def test_cancel_return_is_only_a_request_and_failure_is_explicit(self):
        self.assertEqual(self.transport.cancel_speech(), 0)
        self.library.nvdaController_speakText.assert_not_called()
        self.library.nvdaController_cancelSpeech.return_value = 5
        with self.assertRaises(NvdaUnavailable):
            self.transport.cancel_speech()

    def test_runtime_manager_lazy_imports_nvda_transport_and_allows_patching(self):
        import os
        import subprocess
        import sys
        from unittest.mock import patch
        from elite_access import runtime_manager

        env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
        proc = subprocess.run(
            [
                sys.executable, "-c",
                "import sys, elite_access.runtime_manager as rm, elite_access.access_cli; "
                "assert 'elite_access.nvda' not in sys.modules; "
                "cls = rm.NvdaTransport; "
                "assert 'elite_access.nvda' in sys.modules and cls.__name__ == 'NvdaTransport'",
            ],
            capture_output=True, text=True, env=env, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        sentinel = object()
        with patch.object(runtime_manager, "NvdaTransport", sentinel):
            self.assertIs(runtime_manager.NvdaTransport, sentinel)
        self.assertIs(runtime_manager.NvdaTransport, NvdaTransport)


if __name__ == "__main__":
    unittest.main()
