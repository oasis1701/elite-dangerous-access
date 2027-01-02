"""Synthetic product scope, current model and private fence boundaries."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from elite_access.current_menu_provider import focus_text
from native import current_group_expansion as group, registered_ui_probe as probe
from native.current_menu_content import CurrentMenuUnsupported, prepare_current_menu
from native.current_menu_reader import CurrentMenuReader, FenceRejected
from native.current_read_fence import CurrentReadFence
from native.test_current_group_expansion import Model
from native.test_current_menu_content import BASE, CONTEXT, Fixture
from native.test_current_read_fence import make as fence_fixture
from native import test_registered_ui_probe as registered_fixture
from native.test_ui_scheduler_registry import Session


def _identity(item):
    return (*group._same_item(item), item['class']['qualified_name'])


class ProductModelTests(unittest.TestCase):
    def make(self, expanded=False):
        model = Model(expanded=expanded)
        rows = 0x280000
        model.pack(model.traits+0x28, '<4Q', 0, 0, rows, 3)
        for index, name in enumerate(('isPrototypeOf','hasOwnProperty','propertyIsEnumerable')):
            node, chars = 0x281000+index*0x80, 0x282000+index*0x80
            model.node(node, chars, name, index)
            model.pack(rows+index*64, '<QqIiQ', node,-1,11<<6,index,0x253000)
        dispatch = (group.OBJECT_VTABLE_RVA+0xb0,8)
        module_code = {key: bytes([i+1])*key[1] for i,key in enumerate(group._MODEL_WINDOWS)}
        windows = {key:sha256(raw).hexdigest() for key,raw in module_code.items()}
        module_code[dispatch] = struct.pack('<Q',model.base+0x374090)
        model.io.module_read = lambda *key: module_code[key]
        return model, rows, dispatch, module_code, windows

    def collect(self, model, windows):
        proofs = []
        with patch.object(group,'read_current_named_original_method',return_value=model.original), \
                patch.object(group,'_MODEL_WINDOWS',windows):
            result=group.read_current_group_expansion(model.io,candidate=model.candidate,
                                                      _model_proof_sink=proofs.append)
        proof, = proofs
        return result, proof

    def test_current_model_owned_complete_slots_and_abi_are_in_private_footprint(self):
        for expected in (False,True):
            model, rows, dispatch, code, windows = self.make(expected)
            with self.subTest(expected=expected):
                result,proof = self.collect(model,windows)
                self.assertIs(result['own_dynamic_expanded_value'],expected)
                self.assertIsNone(result['expanded'])
                self.assertIs(proof.reads,model.io)
                self.assertIs(proof.session,model.session)
                self.assertIs(proof.candidate,model.candidate)
                direct_header = (model.traits+0x28,32,model.object+0x28,model.traits,0x98)
                self.assertGreaterEqual(model.calls.count(direct_header),2)
                self.assertIn(direct_header,dict(proof.heap))
                self.assertIn((rows,192,model.traits+0x38,rows,192),dict(proof.heap))
                self.assertEqual(dict(proof.modules),code)
                self.assertEqual(proof.raw[16],int(expected))
                self.assertIn(proof.value_key,dict(proof.heap))

    def test_shadow_unsupported_traits_and_changed_abi_fail_before_issuance(self):
        for cause in ('name_shadow','other_spelling','extra_slot','parent','category','traits_type',
                      'vtable_target','window'):
            model,rows,dispatch,code,windows = self.make()
            with self.subTest(cause=cause):
                if cause=='name_shadow':
                    model.pack(rows,'<Q',model.name)
                elif cause=='other_spelling':
                    model.node(0x281000,0x282000,'expanded',5)
                elif cause=='extra_slot':
                    model.pack(model.traits+0x40,'<Q',4)
                elif cause=='parent':
                    model.pack(model.traits+0x30,'<Q',0x290000)
                elif cause=='category':
                    model.pack(model.traits+0x90,'<I',0x12)
                elif cause=='traits_type':
                    model.pack(model.traits,'<Q',model.base+8)
                elif cause=='vtable_target':
                    code[dispatch]=struct.pack('<Q',model.base+0x374af0)
                else:
                    key=next(iter(windows))
                    code[key]=bytes(key[1])
                proofs=[]
                with patch.object(group,'read_current_named_original_method',return_value=model.original), \
                        patch.object(group,'_MODEL_WINDOWS',windows), self.assertRaises(ValueError):
                    group.read_current_group_expansion(model.io,candidate=model.candidate,
                                                       _model_proof_sink=proofs.append)
                self.assertEqual(proofs,[])

    def test_late_owned_trait_array_change_fails(self):
        model,rows,_dispatch,_code,windows = self.make()
        def mutate(address,*args):
            if address==rows and any(a==address for a,*_ in model.calls):
                model.pack(rows+16,'<I',12<<6)
            return model.read(address,*args)
        model.io.read=mutate
        with self.assertRaisesRegex(ValueError,'changed'):
            self.collect(model,windows)


class ProductFenceTests(unittest.TestCase):
    def make(self, expanded=False):
        fixture=Fixture('local_settings_focus',group.OPTION_ROW)
        session,io,_=fence_fixture()
        report=fixture.report
        session.game=report['game']
        session.module_base=BASE
        io.count=report['request_count']
        named=fixture.details['named_focus']['current_focus']
        row=fixture.details['menu']['focused_summary']['row']
        s,slot,_,_,_=_identity(row)
        field=(s+0x220,32,slot,s,0x240)
        model_pointer=struct.pack('<4Q',12,0,0x600000,0)
        value=(0x620000,32,0x610028,0x620000,32)
        raw=struct.pack('<4Q',1,0,int(expanded),0)
        dependencies=((field,model_pointer),(value,raw))
        for key,data in dependencies:
            io.saved[key]=session.heap[key]=data
        module=((0x500,8),b'modelABI')
        io.modules[module[0]]=session.modules[module[0]]=module[1]
        proof=group._CurrentGroupExpanded(session,io,1,fixture.candidate,_identity(named),_identity(row),
                                          value,raw,dependencies,(module,))
        return fixture,session,io,proof,field,value

    def prepare(self, report, fence=None):
        return prepare_current_menu(report,context=CONTEXT,expected_module_base=BASE,_local_fence=fence)

    def test_one_shot_product_expansion_affects_existing_binding_and_spoken_text(self):
        prepared=[]
        for value in (False,True):
            fixture,session,io,proof,_field,_value=self.make(value)
            fence=CurrentReadFence(io,fixture.report,_group_proof=proof)
            item=self.prepare(fixture.report,fence)
            self.assertIs(item.expanded,value)
            self.assertIn('펼쳐짐' if value else '접힘',focus_text(item))
            self.assertIsNone(self.prepare(fixture.report,fence).expanded)
            self.assertTrue(fence.check(session)['complete'])
            prepared.append(item)
        before,after=prepared
        self.assertEqual(before.content,after.content)
        self.assertEqual(before.context_fingerprint,after.context_fingerprint)
        self.assertNotEqual(before.binding_fingerprint,after.binding_fingerprint)

    def test_model_or_boolean_or_module_change_retires_fresh_fence(self):
        for change in ('model','value','module'):
            fixture,session,io,proof,field,value=self.make()
            fence=CurrentReadFence(io,fixture.report,_group_proof=proof)
            self.assertIs(self.prepare(fixture.report,fence).expanded,False)
            with self.subTest(change=change):
                if change=='model':
                    session.heap[field]=struct.pack('<4Q',12,0,0x640000,0)
                elif change=='value':
                    session.heap[value]=struct.pack('<4Q',1,0,1,0)
                else:
                    session.modules[proof.modules[0][0]]=b'changed!'
                self.assertFalse(fence.check(session)['complete'])
                self.assertTrue(fence.retired)

    def test_public_diagnostics_or_cross_packet_or_copied_report_cannot_publish(self):
        fixture,session,io,proof,_field,_value=self.make()
        report=fixture.report
        fixture.details['group_expansion_research']={'own_dynamic_expanded_value':True,'expanded':True}
        fixture.details['menu']['focused_summary']['expanded']=True
        self.assertIsNone(self.prepare(report).expanded)
        cases=(dict(proof.__dict__),replace(proof,packet_id=2),replace(proof,packet_id=1.0),replace(proof,reads=object()),
               replace(proof,session=object()),replace(proof,candidate=deepcopy(fixture.candidate)))
        for case in cases:
            with self.subTest(kind=type(case).__name__),self.assertRaisesRegex(ValueError,'source_mismatch'):
                CurrentReadFence(io,report,_group_proof=case)
        fence=CurrentReadFence(io,report,_group_proof=proof)
        with self.assertRaises(CurrentMenuUnsupported):
            self.prepare(deepcopy(report),fence)
        fence=CurrentReadFence(io,report,_group_proof=replace(proof,row=proof.focus))
        with self.assertRaises(CurrentMenuUnsupported):
            self.prepare(report,fence)
        io.saved[proof.value_key]=struct.pack('<4Q',1,0,1,0)
        with self.assertRaisesRegex(ValueError,'source_mismatch'):
            CurrentReadFence(io,report,_group_proof=proof)

    def test_reader_pair_cannot_use_same_text_clone_or_retired_fence(self):
        fixture,_session,io,proof,_field,_value=self.make()
        fence=CurrentReadFence(io,fixture.report,_group_proof=proof)
        item=self.prepare(fixture.report,fence)
        guard=object()
        reader=object.__new__(CurrentMenuReader)
        reader._menu_group_expansion=True
        reader._projection_program=None
        reader.plan,reader.prepared,reader.guarded=fence,item,guard
        reader._group_expansion_pair=fence,item,guard
        reader._require_group_expansion_pair(item)
        with self.assertRaises(FenceRejected):
            reader._require_group_expansion_pair(replace(item))
        fence.retire()
        with self.assertRaises(FenceRejected):
            reader._require_group_expansion_pair(item)


class ProductProbeTests(unittest.TestCase):
    def test_private_switch_skips_other_scopes_and_public_switch_cannot_combine(self):
        for scope,expected in (('supported_help',False),('local_settings_focus',True)):
            details=Fixture(scope,group.OPTION_ROW).details
            if expected:
                details['menu']['focused_summary']['role_candidate']='group'
            session=Session()
            plans=[]
            with patch.object(probe,'attach_group_expansion') as attach, \
                    patch.object(probe,'_compile_text_refresh',return_value=None):
                result,*_=registered_fixture.RegisteredProbeTests().run_probe(session,details=True,
                    detail_callback=lambda *_args,**_kw:details,_current_group_expansion=True,
                    read_fence_sink=plans.append)
            self.assertIs(attach.called,expected)
            self.assertIs(result['complete'],not expected)
            if expected:
                self.assertIn('private_group_expansion_proof_missing',result['error']['message'])
                self.assertEqual(plans,[])
        with self.assertRaisesRegex(ValueError,'options_invalid'):
            probe.probe_registered_ui(None,game={},session_id='fixture',details=True,
                _current_group_expansion=True,group_expansion=True,read_fence_sink=lambda _:None)


if __name__=='__main__':
    unittest.main()
