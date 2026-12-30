"""v3.0: unified --json envelope for all 15 commands + MCP structuredContent."""
import importlib.util, io, json, subprocess, sys, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("xkit_v30",ROOT/"scripts"/"xkit.py")
x=importlib.util.module_from_spec(spec); sys.modules[spec.name]=x; spec.loader.exec_module(x)
spec2=importlib.util.spec_from_file_location("mcp_v30",ROOT/"mcp"/"server.py")
srv=importlib.util.module_from_spec(spec2); spec2.loader.exec_module(srv)
COMMANDS=["read","comments","scrape","search","trends","hot","watch","status","user","followers","following","thread","media","search-users","batch"]
class EnvelopeTests(unittest.TestCase):
    def run_json(self,cmd,fn):
        out,err=io.StringIO(),io.StringIO()
        with redirect_stdout(out),redirect_stderr(err):
            try: x._run_json(SimpleNamespace(cmd=cmd,json=True,fn=fn))
            except SystemExit as e: code=e.code
            else: code=0
        return code,json.loads(out.getvalue()),err.getvalue()
    def test_all_commands_accept_json_flag(self):
        # In-process help formatting: spawning 15 interpreters just to read
        # --help was ~60% of the whole suite's wall time. One real
        # subprocess smoke below keeps entrypoint coverage.
        sub=[a for a in x.build_parser()._actions if hasattr(a,"choices") and a.choices][0]
        self.assertEqual(sorted(sub.choices),sorted(COMMANDS))
        for cmd in COMMANDS:
            self.assertIn("--json",sub.choices[cmd].format_help(),cmd)
        p=subprocess.run([sys.executable,str(ROOT/"scripts"/"xkit.py"),"search","--help"],capture_output=True,text=True)
        self.assertIn("--json",p.stdout)
    def test_text_command_envelope(self):
        def fn(a): print(" 1. Alpha  10K"); print("[xkit] channel=trends24 elapsed=1.2s")
        code,d,err=self.run_json("trends",fn)
        self.assertEqual(code,0); self.assertEqual(d["schema_version"],1)
        self.assertEqual(d["command"],"trends"); self.assertTrue(d["ok"])
        self.assertEqual(d["channel"],"trends24"); self.assertEqual(d["elapsed_seconds"],1.2)
        self.assertEqual(d["data"]["items"],[{"rank":1,"title":"Alpha  10K"}])
        self.assertIn("channel=trends24",err)
    def test_failure_still_json_and_exit_code(self):
        def fn(a): print("error: nope"); sys.exit(2)
        code,d,_=self.run_json("read",fn)
        self.assertEqual(code,2); self.assertFalse(d["ok"]); self.assertIn("nope",d["error"])
    def test_native_json_fields_preserved(self):
        def fn(a):
            print(json.dumps({"posts":[{"id":"1"}],"channel":"fx"}))
            print("[xkit] channel=fx elapsed=0.5s",file=sys.stderr)
        code,d,_=self.run_json("search",fn)
        self.assertEqual(d["posts"],[{"id":"1"}]); self.assertEqual(d["channel"],"fx")
        self.assertEqual(d["command"],"search")
    def test_channel_line_on_stderr_captured(self):
        def fn(a):
            print(json.dumps({"query":"q","via":"merged[x]","posts":[]}))
            print("[xkit] nitter: no instance",file=sys.stderr)
            print("[xkit] channel=merged-search elapsed=2.5s",file=sys.stderr)
        code,d,err=self.run_json("search",fn)
        self.assertEqual(d["channel"],"merged-search"); self.assertEqual(d["elapsed_seconds"],2.5)
        self.assertEqual(err.count("channel=merged-search"),1)
        self.assertIn("nitter: no instance",err)
    def test_status_channel_not_null(self):
        def fn(a): print("OK   fxembed  fine")
        _,d,_=self.run_json("status",fn)
        self.assertEqual(d["channel"],"health-matrix")
    def test_unexpected_exception_still_json(self):
        def fn(a): raise RuntimeError("boom")
        code,d,_=self.run_json("read",fn)
        self.assertEqual(code,1); self.assertFalse(d["ok"]); self.assertIn("boom",d["error"])
    def test_status_probes_structured(self):
        def fn(a): print("OK   fxembed  fine"); print("DOWN nitter   dead")
        _,d,_=self.run_json("status",fn)
        self.assertEqual([c["status"] for c in d["data"]["channels"]],["OK","DOWN"])
class McpV30Tests(unittest.TestCase):
    def test_all_tools_json_and_output_schema(self):
        tools=srv.tool_list(); self.assertEqual(len(tools),15)
        for t in tools:
            self.assertIn("json",t["inputSchema"]["properties"],t["name"])
            self.assertIn("outputSchema",t)
    def test_any_tool_structured_content(self):
        payload={"schema_version":1,"command":"hot","ok":True,"channel":"newsnow","elapsed_seconds":0.1,"data":{"items":[]}}
        p=subprocess.CompletedProcess([],0,json.dumps(payload),"[xkit] channel=newsnow")
        with mock.patch.object(subprocess,"run",return_value=p) as run:
            r=srv.handle({"id":1,"method":"tools/call","params":{"name":"xkit_hot","arguments":{"platform":"weibo","json":True}}})["result"]
        self.assertEqual(run.call_args.args[0][3:5],["hot","--json"])
        self.assertIn("--json",run.call_args.args[0])
        self.assertEqual(r["structuredContent"],payload); self.assertFalse(r["isError"])
if __name__=="__main__": unittest.main()
