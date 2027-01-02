import copy, unittest
from types import SimpleNamespace
from unittest.mock import patch
from native import registered_ui_probe as probe

class JoinTests(unittest.TestCase):
 def fixture(self):
  c={'as3':'0x20000','owner_slot':'0x22000','traits':'0x24000','display':'0x26000','class':{'qualified_name':'core.components::Button'}}
  rev={**copy.deepcopy(c),'owner_slot':'0x88000'}
  e={'native_packet_id':1,'build_id':probe.BUILD_ID,'focus_item':copy.deepcopy(c),'local_enabled_evidence':{'local_enabled':True},'state_signal':{'state':'dispatch_original_observed'}}
  o={'item':{k:v for k,v in c.items() if k!='class'},'class':copy.deepcopy(c['class']),'native_packet_id':1,'build_id':probe.BUILD_ID}
  h={'native_packet_id':1,'build_id':probe.BUILD_ID,'focus_item':copy.deepcopy(o['item']),'reverse_button_item':rev,'source_bound_selectable_value':False}
  return SimpleNamespace(session=SimpleNamespace(packet_id=1,build_id=probe.BUILD_ID)),{'details':{'focus_input_scope':{'current_focus':c},'enabled_contract':e,'home_select_predicate':h,'focus_original_methods':o}}
 def test_same_leaf_two_real_owner_slots_yields_only_research(self):
  io,c=self.fixture();probe.attach_ui_enabled_research_join(io,c);r=c['details']['ui_enabled_research']
  self.assertTrue(r['local_enabled']);self.assertFalse(r['source_bound_selectable']);self.assertIsNone(r['enabled']);self.assertFalse(r['product_eligible']);self.assertTrue(r['caller_native_end_required']);self.assertFalse(r['state_signal_skin_consumer_verified'])
 def test_foreign_packet_focus_class_bool_rejected(self):
  for kind in ('packet','packet_bool','as3','traits','display','owner','class','reverse_class','local_int','select_int'):
   io,c=self.fixture();d=c['details'];e=d['enabled_contract'];h=d['home_select_predicate']
   if kind=='packet':h['native_packet_id']=2
   elif kind=='packet_bool':h['native_packet_id']=True
   elif kind in ('as3','traits','display'):h['reverse_button_item'][kind]='0x90000'
   elif kind=='owner':e['focus_item']['owner_slot']='0x90000'
   elif kind=='class':e['focus_item']['class']['qualified_name']='foreign'
   elif kind=='reverse_class':h['reverse_button_item']['class']['qualified_name']='foreign'
   elif kind=='local_int':e['local_enabled_evidence']['local_enabled']=1
   else:h['source_bound_selectable_value']=0
   with self.subTest(kind=kind),self.assertRaises(ValueError):probe.attach_ui_enabled_research_join(io,c)
   self.assertNotIn('ui_enabled_research',d)
 def test_optin_is_strict_and_cannot_bypass_prior_flags(self):
  for kw in ({'ui_enabled_research':1},{'ui_enabled_research':True},{'ui_enabled_research':True,'enabled_contract':True}):
   with self.subTest(kw=kw),self.assertRaisesRegex(ValueError,'enabled_join_options_invalid'):
    probe.probe_registered_ui(None,game={},session_id='fixture',**kw)
 def test_default_old_conflicting_flags_remain_rejected(self):
  with self.assertRaisesRegex(ValueError,'enabled_contract_options_invalid'):
   probe.probe_registered_ui(None,game={},session_id='fixture',details=True,focus_only=True,focus_input_scope=True,
    enabled_contract=True,enabled_local_value=True,enabled_state_signal=True,input_method_link=True,home_select_predicate=True,focus_named_original=True)
class FullProbeTests(JoinTests):
 def test_same_probe_sequence_end_and_fail_closed(self):
  from native.test_registered_ui_probe import RegisteredProbeTests
  from native.test_ui_scheduler_registry import Session
  for bad in (None,'exception','packet','identity','chain'):
   with self.subTest(bad=bad):
    session=Session();seen=[]; _io,fixture=self.fixture(); d=fixture['details']
    def attach_scope(io,base,details):
     details['focus_input_scope']=copy.deepcopy(d['focus_input_scope']);details['focus_original_methods']=copy.deepcopy(d['focus_original_methods'])
    def attach_link(io,candidate):seen.append(('link',io.session.packet_id))
    def attach_predicate(io,candidate):
     seen.append(('predicate',io.session.packet_id));candidate['details']['home_select_predicate']=copy.deepcopy(d['home_select_predicate'])
    def attach_enabled(io,candidate,**kwargs):
     seen.append(('enabled',io.session.packet_id));self.assertEqual(kwargs,{'state_signal':True,'local_value':True});candidate['details']['enabled_contract']=copy.deepcopy(d['enabled_contract'])
    def end():
     if bad=='exception':raise ValueError('fixture_end_failure')
     count=session.command_id-1;session.packet_id=None
     return {'packet_id':2 if bad=='packet' else 1,'pending':False,'validated':True,'commands':count,
      'identity_and_file_verified_at_end':bad!='identity','mapping_validation':'packet_observed_pages_initial_ranges_and_end_v3'}
    session.end=end
    with patch.object(probe,'attach_focus_input_scope',side_effect=attach_scope),patch.object(probe,'attach_input_route_gate'),patch.object(probe,'attach_input_method_link',side_effect=attach_link),patch.object(probe,'attach_home_select_predicate',side_effect=attach_predicate),patch.object(probe,'attach_enabled_contract',side_effect=attach_enabled):
     result,*_=RegisteredProbeTests().run_probe(session,chain_change=(bad=='chain'),details=True,focus_only=True,focus_input_scope=True,
      focus_named_original=True,focus_original_selectors=[probe.HOME_SELECT_INTERFACE_SELECTOR],
      input_method_link=True,home_select_predicate=True,enabled_contract=True,enabled_state_signal=True,
      enabled_local_value=True,ui_enabled_research=True)
    self.assertEqual(seen,[('link',1),('predicate',1),('enabled',1)]);self.assertEqual(result['complete'],bad is None,result.get('error'))
    if bad is not None:self.assertNotIn('candidates',result)
    else:self.assertTrue(result['candidates'][0]['details']['ui_enabled_research']['native_end_verified'])

if __name__=='__main__':unittest.main(verbosity=2)

