from contextlib import redirect_stderr, redirect_stdout
import io,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch,MagicMock
from native import current_home_select_predicate as helper
from native import registered_ui_probe as module
from native import test_home_select_probe_integration as existing
from native import test_registered_ui_probe as fixtures
from native.test_ui_scheduler_registry import Session

def endpoint():
 return {'operand_qname':{},'binding':{},'method_table':{},'current_dispatch':{},'original_body':{},
         'instruction_symbols':{},'function_executed':False,
         'condition':'select_at_43','product_eligible':False,'property_lookup_verified':False,
         'actual_invocation_verified':False,'enabled':None,'activation_available':None}
class WireTests(unittest.TestCase):
 def test_attach_true_and_false_keep_same_packet_and_limits(self):
  for enabled in (False,True):
   with self.subTest(enabled=enabled):
    c=existing.HomePredicateAttachTests().candidate();s=SimpleNamespace(phase='outer',session=SimpleNamespace(packet_id=7));result=existing.pending()
    if enabled:result['select_endpoint']=endpoint()
    with patch.object(helper,'read_current_home_select_predicate',return_value=result) as read:
     module.attach_home_select_predicate(s,c,include_select_endpoint=enabled)
    self.assertIs(read.call_args.args[0],s);self.assertEqual(s.phase,'outer')
    self.assertEqual((read.call_args.kwargs['max_reads'],read.call_args.kwargs['max_seconds']),(3000,3))
    self.assertEqual(read.call_args.kwargs.get('include_select_endpoint'),True if enabled else None)
    self.assertEqual('select_endpoint' in c['details']['home_select_predicate'],enabled)
 def test_endpoint_poison_or_missing_is_not_attached(self):
  for field,value in [('missing',None),('condition','toggle_at_31'),('product_eligible',True),('property_lookup_verified',True),('function_executed',True),('actual_invocation_verified',True),('enabled',True),('activation_available',False)]:
   with self.subTest(field=field):
    c=existing.HomePredicateAttachTests().candidate();s=SimpleNamespace(phase='outer',session=SimpleNamespace(packet_id=7));r=existing.pending();ep=endpoint()
    if field!='missing':ep[field]=value;r['select_endpoint']=ep
    with patch.object(helper,'read_current_home_select_predicate',return_value=r),self.assertRaises(ValueError):module.attach_home_select_predicate(s,c,include_select_endpoint=True)
    self.assertNotIn('home_select_predicate',c['details']);self.assertEqual(s.phase,'outer')
 def test_direct_probe_requires_all_options_and_exact_bool_before_packet(self):
  for settings in ({'select_endpoint':True},{**existing.options(),'select_endpoint':1},{**existing.options(),'select_endpoint':True,'focus_input_scope':False}):
   s=Session()
   with self.subTest(settings=settings),self.assertRaises(ValueError):fixtures.RegisteredProbeTests().run_probe(s,**settings)
   self.assertEqual(s.calls,[]);self.assertIsNone(s.packet_id)
 def test_direct_attach_rejects_nonbool_and_wrong_packet(self):
  c=existing.HomePredicateAttachTests().candidate();s=SimpleNamespace(phase='outer',session=SimpleNamespace(packet_id=7))
  with patch.object(helper,'read_current_home_select_predicate') as read,self.assertRaises(ValueError):module.attach_home_select_predicate(s,c,include_select_endpoint=1)
  read.assert_not_called()
  r=existing.pending(8);r['select_endpoint']=endpoint()
  with patch.object(helper,'read_current_home_select_predicate',return_value=r),self.assertRaises(ValueError):module.attach_home_select_predicate(s,c,include_select_endpoint=True)
 def test_probe_endpoint_is_between_input_link_and_one_end_and_invalidates_on_end_failure(self):
  for fail in (False, True):
   with self.subTest(fail=fail):
    session=Session();session.end_failure=fail;order=[]
    def input_link(reader,candidate):
     order.append('link');candidate['details']['input_method_link']={'fixture':True}
    def predicate(reader,candidate,*,include_select_endpoint=False):
     self.assertIs(include_select_endpoint,True);self.assertEqual(order,['link'])
     self.assertIs(reader.session,session);self.assertIsNotNone(session.packet_id)
     order.append('endpoint');reader.read(session.component,8,session.owner,session.component,0x158)
     value=existing.pending(session.packet_id);value['select_endpoint']=endpoint();candidate['details']['home_select_predicate']=value
    opts=existing.options();opts['select_endpoint']=True
    with patch.object(module,'attach_focus_input_scope'),patch.object(module,'attach_input_route_gate'),patch.object(module,'attach_input_method_link',side_effect=input_link),patch.object(module,'attach_home_select_predicate',side_effect=predicate):
     result,*_=fixtures.RegisteredProbeTests().run_probe(session,**opts)
    self.assertEqual(order,['link','endpoint']);self.assertEqual(result['complete'],not fail)
    if fail:self.assertNotIn('candidates',result)
    else:
     self.assertTrue(result['packet_end']['validated']);self.assertFalse(result['product_eligible'])
     self.assertIn('select_endpoint',result['candidates'][0]['details']['home_select_predicate'])
 def test_cli_endpoint_without_predicate_rejected_before_state_or_output(self):
  with tempfile.TemporaryDirectory() as temp:
   p=Path(temp);out=p/'out'
   with patch.object(module,'require_current_state') as state,patch.object(module,'ModuleWatchSession') as session,redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
    module.main(['--state',str(p/'state'),'--collector',str(p/'collector'),'--output',str(out),'--select-endpoint'])
   state.assert_not_called();session.assert_not_called();self.assertFalse(out.exists())
 def test_cli_passes_explicit_true_and_closure_checks_before_after(self):
  s=Session();s.digest='fake'; state={'game':s.game,'session_id':'invented'};ctx=MagicMock();ctx.__enter__.return_value=s
  with tempfile.TemporaryDirectory() as temp:
   p=Path(temp);selector=p/'selector.json';selector.write_text(json.dumps([module.HOME_SELECT_INTERFACE_SELECTOR]),encoding='utf8')
   with patch.object(module,'require_current_state',return_value=(state,None,{})),patch.object(module,'state_key',return_value='fixture'),patch.object(module,'ModuleWatchSession',return_value=ctx),patch.object(module,'_home_select_source_closure',return_value={'fixture':'same'}) as closure,patch.object(module,'probe_registered_ui',return_value={'complete':True,'product_eligible':False}) as probe,redirect_stdout(io.StringIO()):
    code=module.main(['--state',str(p/'state'),'--collector',str(p/'collector'),'--output',str(p/'out'),'--select-endpoint','--home-select-predicate','--input-method-link','--focus-input-scope','--focus-only','--focus-named-original','--focus-original-selectors',str(selector)])
   self.assertEqual(code,0);self.assertIs(probe.call_args.kwargs['select_endpoint'],True);self.assertEqual(closure.call_count,2)
if __name__=='__main__':unittest.main(verbosity=2)
