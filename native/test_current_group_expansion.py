"""Invented current group memory and the supported 52-byte original profile."""
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from native import current_group_expansion as group
from native import registered_ui_probe as probe
from native import test_registered_ui_probe as fixtures
from native.abc_input_instructions import decode_input_instructions
from native.registered_ui_acquisition import required_source_paths
from native.test_as3_dynamic_property import DynamicMemory
from native.test_ui_scheduler_registry import Session

ROOT = Path(__file__).resolve().parents[1]


def original_profile():
    # Current build's bounded original. All addresses and runtime objects in
    # the rest of this test are invented, including the ABC name caches.
    code = bytes.fromhex(
        'd030d066d412d1619c235dea1c5d3a603a66c91b26272cf212d066d412669d232'
        'cc504d066d412669c2355024a3a044fea1c0147')
    data = {'index':2388, 'kind':0, 'namespace_id':849, 'auxiliary':0xffffffff,
            'string_id':1546, 'string':{'text':'_data'}, 'raw_hex':'51030000ffffffff0a06000000000000',
            'original_namespace':{'native_kind':3,'uri_text':''}}
    expanded = {'index':4508, 'kind':2, 'namespace_id':154, 'auxiliary':0xffffffff,
                'string_id':581, 'string':{'text':'expanded'}, 'raw_hex':'9a000000ffffffff4502000002000000'}
    instructions = decode_input_instructions(code)
    for row in instructions:
        if row['offset'] in (3,26,36):
            row['multiname'] = deepcopy(data)
        elif row['offset'] in (7,39):
            row['multiname'] = deepcopy(expanded)
    method = {'state':'original_instructions_and_current_names',
              'declaration':{'class':{'qualified_name':'frontend.components::OptionItemRenderer'}},
              'original_body':{'method_id':3582, 'code_hex':code.hex(), 'code_sha256':sha256(code).hexdigest(),
                  'header':{'code_length':52,'max_stack':9,'local_count':2,'init_scope_depth':12,'max_scope_depth':13},
                  'exceptions':[],'trait_count':0,'original_runtime_cursor_verified':True},
              'instruction_symbols':{'instructions':instructions}}
    return {'class':{'qualified_name':'frontend.components::OptionItemRenderer'},
            'selectors':[{'name':'setExpanded','namespace_kind_low4':0,'namespace_uri':'','storage_kind':11}],
            'methods':[method], 'all_callback_dependencies_rechecked':True,
            'selected_current_metadata_rechecked':True,'product_eligible':False}


def item(s, slot, t, d, cls):
    return {'as3':hex(s), 'owner_slot':hex(slot), 'traits':hex(t), 'display':hex(d),
            'class':{'qualified_name':cls}}


class Model(DynamicMemory):
    def __init__(self, *, renderer=0x100000, expanded=True):
        super().__init__()
        s, t, d = self.s, self.t, self.d = renderer, 0x111000, 0x112000
        self.vector_data, named_slot = 0x113000, 0x114000
        row_slot = self.vector_data + 0x10
        row = item(s,row_slot,t,d,group.OPTION_ROW)
        root = item(0x120000,0x121000,0x122000,0x123000,'OptionScreen2App')
        leaf = {**row, 'owner_slot':hex(named_slot), 'root':root,
                'same_current_root_membership_verified':True,'strong_reference_verified':True,
                'display_bridge_roundtrip_verified':True}
        chain = {'root':root['display']}
        self.focus = {'row':row, 'leaf':row, 'role_candidate':'group', 'native_class':group.OPTION_ROW,
            'focused':True, 'current_row_membership_verified':True, 'logical_order_verified':True,
            'visible_within_root':True, 'expanded':None, 'index_zero_based':0,
            'option_list':{'class':{'qualified_name':'frontend.components::OptionList'}},
            'logical_renderer_vector':{'count':1, 'data':hex(self.vector_data),
                'order_source':'current_visible_item_renderers_vector', 'current_display_membership_verified':True,
                'elements':[{'as3':hex(s),'display':hex(d),'value_address':hex(self.vector_data),'index_zero_based':0}]}}
        self.candidate = {'root':root,'root_class':'OptionScreen2App','target_mask_and_gate_pass':True,'chain':chain,
            'details':{'menu_state':'local_settings_focus','named_and_content_focus_agree':True,
                'menu':{'chain':chain,'focused_summary':self.focus,'focused_leaf_candidate':row},
                'named_focus':{'current_focus':leaf,'all_dependencies_rechecked':True}}}
        self.original = original_profile()
        self.original['item'] = {k:leaf[k] for k in ('as3','owner_slot','traits','display')}
        self.original['native_packet_id'] = 5
        self.session = SimpleNamespace(packet_id=5, module_base=self.base, build_id=group.BUILD_ID)
        self.io = SimpleNamespace(session=self.session, phase=group.PHASE, read=self.read)
        self.field = s+0x220
        self.pack(row_slot,'<Q',s)
        self.pack(s+0x28,'<Q',t)
        self.pack(self.field,'<4Q',0xc,0,self.object,0)
        self.node(self.name,0x7001,'expanded',0x5bc1e7)
        self.pack(self.values+16,'<B',int(expanded))

        # Invent a current ABC/VM cache with the two real operand descriptors.
        method, = self.original['methods']
        decl = method['declaration']
        self.file, self.file_slot, self.abc = 0x130000, 0x131000, 0x132000
        decl.update(traits=hex(t),abc_file=hex(self.file),abc_file_owner_slot=hex(self.file_slot))
        pool, cache, self.nscache, table = 0x200000, 0x220000, 0x230000, 0x240000
        self.nsset, self.members, vm = 0x250000,0x251000,0x252000
        default, private, uri, private_node = 0x253000,0x254000,0x255000,0x256000
        self.pack(self.file_slot,'<Q',self.file)
        self.pack(self.file,'<Q',self.base+group.VT['file'])
        self.pack(self.file+0xa0,'<Q',self.abc)
        self.pack(self.abc,'<Q',self.base+group.VT['abc'])
        self.pack(self.abc+0x148,'<3Q',pool,4600,4600)
        self.pack(self.file+0x58,'<3Q',cache,1600,1600)
        self.pack(self.file+0x40,'<3Q',self.nscache,155,155)
        self.pack(self.file+0x38,'<Q',table)
        self.pack(table,'<2Qq4Q',1,0,-1,0,849,2**64-1,private)
        self.pack(cache+1546*8,'<Q',private_node)
        self.pack(cache+581*8,'<Q',self.name)
        self.node(private_node,0x257000,'_data',0x117)
        self.pack(self.nscache+154*8,'<Q',self.nsset)
        self.pack(self.nsset,'<Q',self.base+group.VT['namespace_set'])
        self.pack(self.nsset+0x28,'<3Q',self.members,2,2)
        self.pack(self.members,'<2Q',private,default)
        self.pack(self.file+0x28,'<Q',vm)
        self.pack(vm+0x1d8,'<Q',default)
        for ns, kind in ((default,0),(private,3)):
            self.pack(ns,'<Q',self.base+group.VT['namespace'])
            self.pack(ns+0x28,'<B',kind)
            self.pack(ns+0x38,'<Q',uri)
        self.pack(pool+2388*16,'<4I',849,0xffffffff,1546,0)
        self.pack(pool+4508*16,'<4I',154,0xffffffff,581,2)
        self.slots = 0x260000
        self.pack(t+0x28,'<4Q',0,0,self.slots,1)
        self.pack(self.slots,'<QqIiQ',private_node,-1,2<<6,0x220,private)

    def collect(self):
        def current_original(io, **kwargs):
            assert io.session is self.session and io.phase == group.PHASE
            assert kwargs['item'] is self.candidate['details']['named_focus']['current_focus']
            assert kwargs['selector'] == group.SELECTOR
            return self.original
        with patch.object(group,'read_current_named_original_method',side_effect=current_original):
            return group.read_current_group_expansion(self.io,candidate=self.candidate)


class GroupReads(unittest.TestCase):
    def test_two_current_renderers_follow_current_model_and_keep_product_value_null(self):
        before = Model(expanded=False)
        after = Model(renderer=0x101000,expanded=True)
        for m, expected in ((before,False),(after,True)):
            with self.subTest(expected=expected):
                result = m.collect()
                self.assertIs(result['own_dynamic_expanded_value'],expected)
                self.assertIsNone(result['expanded'])
                self.assertIsNone(m.focus['expanded'])
                for name in ('runtime_property_lookup_verified','expanded_semantics_verified',
                             'actual_invocation_verified','product_eligible'):
                    self.assertIs(result[name],False)
                self.assertEqual(result['original_method_id'],3582)
                self.assertEqual(result['data_field']['address'],hex(m.field))
                self.assertEqual(result['own_dynamic_property']['object_owner_slot'],m.field+16)
                key = (m.field,32,m.vector_data+16,m.s,0x240)
                self.assertGreaterEqual(m.calls.count(key),2)
        self.assertFalse(any(address==before.field for address,*_ in after.calls))

    def test_foreign_row_and_root_rejected_before_any_read(self):
        for which in ('vector','named_focus','root','wrong_role'):
            m=Model()
            with self.subTest(which=which):
                if which=='vector':
                    m.focus['logical_renderer_vector']['elements'][0]['as3']='0x110000'
                elif which=='named_focus':
                    m.candidate['details']['named_focus']['current_focus']['as3']='0x110000'
                elif which=='root':
                    m.candidate['root']={**m.candidate['root'],'as3':'0x110000'}
                else:
                    m.focus['role_candidate']='choice'
                with self.assertRaises(ValueError):
                    m.collect()
                self.assertEqual(m.calls,[])

    def test_missing_name_namespace_wrong_member_and_wrong_storage_fail_closed(self):
        for which in ('wrong_member','wrong_abc_operand','wrong_private_namespace','wrong_kind','nonbool',
                      'weak_payload','null_payload','noncanonical_bool','detached_row'):
            m=Model()
            with self.subTest(which=which):
                if which=='wrong_member':
                    m.pack(m.members+8,'<Q',0x254000)
                elif which=='wrong_abc_operand':
                    m.pack(0x200000+4508*16+12,'<I',0)
                elif which=='wrong_private_namespace':
                    m.pack(m.slots+24,'<Q',0x253000)
                elif which=='wrong_kind':
                    m.pack(m.slots+16,'<I',3<<6)
                elif which=='nonbool':
                    m.pack(m.values,'<I',12)
                elif which=='weak_payload':
                    m.pack(m.field,'<I',0x20c)
                elif which=='null_payload':
                    m.pack(m.field+16,'<Q',0)
                elif which=='noncanonical_bool':
                    m.pack(m.values+16,'<B',2)
                else:
                    m.pack(m.vector_data+16,'<Q',0x110000)
                with self.assertRaises(ValueError):
                    m.collect()
                self.assertIsNone(m.focus['expanded'])

    def test_late_change_to_dynamic_boolean_is_rejected(self):
        m=Model()
        def mutate(address,*args):
            if address==m.values and any(a==address for a,*_ in m.calls):
                m.pack(m.values+16,'<B',0)
            return m.read(address,*args)
        m.io.read=mutate
        with self.assertRaisesRegex(ValueError,'changed'):
            m.collect()

    def test_packet_change_after_current_read_is_rejected(self):
        m=Model()
        def change_packet(*key):
            raw=m.read(*key)
            m.session.packet_id=6
            return raw
        m.io.read=change_packet
        with self.assertRaisesRegex(ValueError,'current_uncached_packet_required'):
            m.collect()

    def test_original_selector_body_and_declaring_identity_are_required(self):
        for which in ('wrong_packet','wrong_traits','wrong_symbol','different_profile'):
            m=Model()
            with self.subTest(which=which):
                method,=m.original['methods']
                if which=='wrong_packet':
                    m.original['native_packet_id']=7
                elif which=='wrong_traits':
                    method['declaration']['traits']='0x121000'
                elif which=='wrong_symbol':
                    method['instruction_symbols']['instructions'][5]['multiname']['string']['text']='other'
                else:
                    method['original_body']['header']['max_stack']=8
                with self.assertRaises(ValueError):
                    m.collect()
                self.assertEqual(m.calls,[])


class GroupProbe(unittest.TestCase):
    def test_opt_in_is_research_only_and_conflicts_fail_before_reads(self):
        for options in ({'group_expansion':1},{'group_expansion':True},
                        {'group_expansion':True,'details':True,'focus_only':True},
                        {'group_expansion':True,'details':True,'read_fence_sink':lambda _:None}):
            s=Session()
            with self.subTest(options=options),self.assertRaisesRegex(ValueError,'group_expansion_options'):
                fixtures.RegisteredProbeTests().run_probe(s,**options)
            self.assertEqual(s.calls,[])
        with patch.object(probe,'attach_group_expansion') as attach:
            report,*_=fixtures.RegisteredProbeTests().run_probe(details=True)
            self.assertTrue(report['complete'])
            attach.assert_not_called()

    def test_pending_result_requires_current_packet_and_one_actual_end(self):
        for fail in (False,True):
            session=Session()
            session.end_failure=fail
            def helper(io, *, candidate):
                self.assertIs(io.session,session)
                self.assertEqual(io.phase,group.PHASE)
                self.assertIsNotNone(session.packet_id)
                return {'native_packet_id':session.packet_id,'build_id':group.BUILD_ID,
                    'kind':'current_group_expansion_research','state':'pending_caller_packet_validation',
                    'all_helper_callback_dependencies_rechecked':True,'own_dynamic_expanded_value':False,
                    'expanded':None,'runtime_property_lookup_verified':False,'expanded_semantics_verified':False,
                    'actual_invocation_verified':False,'product_eligible':False}
            with self.subTest(fail=fail),patch.object(group,'read_current_group_expansion',side_effect=helper):
                result,*_=fixtures.RegisteredProbeTests().run_probe(session,details=True,group_expansion=True)
                self.assertIs(result['complete'],not fail)
                if fail:
                    self.assertNotIn('candidates',result)
                else:
                    details=result['candidates'][0]['details']
                    self.assertIs(details['group_expansion_research']['own_dynamic_expanded_value'],False)
                    self.assertIsNone(details['group_expansion_research']['expanded'])


    def test_cli_source_closure_checks_every_dependency_before_and_after(self):
        paths = required_source_paths(ROOT, entrypoints=('native.current_group_expansion',))
        for stage in ('same','before_missing','after_changed'):
            with self.subTest(stage=stage),TemporaryDirectory() as folder:
                project=Path(folder)/'source'
                for name in paths:
                    target=project/name
                    target.parent.mkdir(parents=True,exist_ok=True)
                    target.write_bytes((ROOT/name).read_bytes())
                helper=project/'native/current_group_expansion.py'
                if stage=='before_missing':
                    helper.unlink()
                state={'game':{},'session_id':'synthetic'}
                out=Path(folder)/'out'
                session=MagicMock(digest='fixture')
                session.__enter__.return_value=session
                def execute(session, **kwargs):
                    self.assertIs(kwargs['group_expansion'],True)
                    if stage=='after_changed':
                        helper.write_bytes(helper.read_bytes()+b'\n# fixture changed\n')
                    return {'complete':True,'candidates':[{'research_only':True}]}
                with patch.object(probe,'ROOT',project),patch.object(probe,'ModuleWatchSession',return_value=session) as opening, \
                     patch.object(probe,'require_current_state',return_value=(state,None,{})), \
                     patch.object(probe,'state_key',return_value='same'), \
                     patch.object(probe,'probe_registered_ui',side_effect=execute),redirect_stdout(StringIO()):
                    result=probe.main(['--state','fixture','--collector','fixture','--output',str(out),
                                       '--details','--group-expansion'])
                summary=json.loads((out/'summary.json').read_bytes())
                self.assertIs(summary['complete'],stage=='same')
                self.assertEqual(result,0 if stage=='same' else 2)
                if stage=='before_missing':
                    opening.assert_not_called()
                    self.assertNotIn('candidates',summary)
                elif stage=='after_changed':
                    self.assertEqual(summary['error']['message'],'registered_ui_group_expansion_source_closure_changed')
                    self.assertNotIn('candidates',summary)
                else:
                    provenance=summary['provenance']
                    self.assertEqual(provenance['group_expansion_source_closure_before'],
                                     provenance['group_expansion_source_closure_after'])
                    self.assertIn('native/current_group_expansion.py',
                                  provenance['group_expansion_source_closure_after'])


if __name__=='__main__':
    unittest.main()
