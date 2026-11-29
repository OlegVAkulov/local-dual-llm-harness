import hashlib
import json
import os
import sqlite3
from pathlib import Path
from contextlib import closing
import subprocess
import sys
import tempfile
from threading import Event, Thread
import time
from typing import TypedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen

os.environ["LANGSMITH_TRACING"] = "false"

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


def digest(data):
    return hashlib.sha256(data).hexdigest()


class State(TypedDict, total=False):
    approved_plan: str
    plan: str
    a: str
    b: str
    artifact: str
    accepted: str
    delivered: str


def plan_gate(state):
    if state['approved_plan'] != digest(state['plan'].encode()):
        raise ValueError('stale plan approval')
    return {}


def call(base, model):
    payload = json.dumps({'model':model,'messages':[{'role':'user','content':'fixture'}]}).encode()
    request = Request(base+'/v1/chat/completions', data=payload, headers={'Content-Type':'application/json'})
    with urlopen(request, timeout=4) as response:
        return json.load(response)['choices'][0]['message']['content']


def make_graph(saver, scratch, bases):
    target = scratch/'delivered.txt'

    def accept(state):
        artifact = state['a'] + '\n' + state['b'] + '\n'
        assert artifact == 'first\nsecond\n'
        return {'artifact':artifact,'accepted':digest(artifact.encode())}

    def deliver(state):
        data = state['artifact'].encode()
        assert digest(data) == state['accepted']
        if target.exists():
            assert digest(target.read_bytes()) == state['accepted']
            return {'delivered':state['accepted']}
        temporary = target.with_suffix('.staged')
        temporary.write_bytes(data)
        temporary.replace(target)
        with (scratch/'actual-writes.txt').open('a',encoding='utf-8') as log:
            log.write('write\n')
        os._exit(23)

    builder = StateGraph(State)
    builder.add_node('plan_gate', plan_gate)
    builder.add_node('worker_a', lambda _: {'a':call(bases[0], 'first')})
    builder.add_node('worker_b', lambda _: {'b':call(bases[1], 'second')})
    builder.add_node('accept', accept)
    builder.add_node('deliver', deliver)
    builder.add_edge(START,'plan_gate')
    builder.add_edge('plan_gate','worker_a')
    builder.add_edge('plan_gate','worker_b')
    builder.add_edge(['worker_a','worker_b'],'accept')
    builder.add_edge('accept','deliver')
    builder.add_edge('deliver',END)
    return builder.compile(checkpointer=saver)


def worker(scratch, action, bases):
    config = {'configurable':{'thread_id':'run'}}
    with SqliteSaver.from_conn_string(str(scratch/'checkpoints.db')) as saver:
        graph = make_graph(saver,scratch,bases)
        if action=='first':
            graph.invoke({'plan':'fixture','approved_plan':digest(b'fixture')},config,durability='sync')
        elif action=='stale':
            try:
                graph.invoke({'plan':'changed','approved_plan':digest(b'old')},
                             {'configurable':{'thread_id':'stale'}},durability='sync')
            except ValueError as error:
                assert str(error)=='stale plan approval'
                return
            raise AssertionError('stale plan was allowed')
        else:
            if action=='after_failure':
                pending = [(task.name,task.error is not None,task.result) for task in graph.get_state(config).tasks]
                print(json.dumps({'persisted_tasks':pending}),flush=True)
            value = graph.invoke(None,config,durability='sync')
            assert value['delivered']==digest(b'first\nsecond\n')
            print(json.dumps({'delivery_sha256':value['delivered']}),flush=True)


def verify_interrupt(scratch):
    callback = scratch/'interrupt-side-effects.txt'
    cfg = {'configurable':{'thread_id':'waiting'}}
    def effect_then_pause(_):
        with callback.open('a',encoding='utf-8') as log:
            log.write('effect\n')
        decision = interrupt({'requires':'approval'})
        return {'plan':decision}
    def make(saver):
        b=StateGraph(State)
        b.add_node('wait',effect_then_pause)
        b.add_edge(START,'wait')
        b.add_edge('wait',END)
        return b.compile(checkpointer=saver)
    with SqliteSaver.from_conn_string(str(scratch/'wait.db')) as saver:
        assert make(saver).invoke({},cfg,durability='sync')['__interrupt__']
    with SqliteSaver.from_conn_string(str(scratch/'wait.db')) as saver:
        assert make(saver).invoke(Command(resume='approved'),cfg,durability='sync')['plan']=='approved'
    observed=callback.read_text(encoding='utf-8').splitlines()
    assert observed==['effect','effect']
    print(json.dumps({'naive_effect_reexecuted_on_resume':len(observed)}),flush=True)


def run():
    calls={'first':0,'second':0}
    received_a=Event()

    def first_result_is_durable():
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            with closing(sqlite3.connect(scratch/'checkpoints.db', timeout=1)) as db:
                row = db.execute("SELECT 1 FROM writes WHERE thread_id=? AND channel=? LIMIT 1",
                                 ('run', 'a')).fetchone()
            if row:
                return True
            time.sleep(.02)
        return False

    def provider(name):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*_):
                pass
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                assert self.path=='/v1/chat/completions' and body['model']==name
                calls[name]+=1
                status=200
                if name=='first':
                    received_a.set()
                elif calls[name]==1:
                    assert received_a.wait(2)
                    assert first_result_is_durable()
                    status=503
                payload=json.dumps({'choices':[{'message':{'content':name}}]}).encode()
                self.send_response(status)
                self.send_header('Content-Length',str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
        return ThreadingHTTPServer(('127.0.0.1',0),Handler)
    with tempfile.TemporaryDirectory() as tmp, provider('first') as first, provider('second') as second:
        scratch=Path(tmp)
        bases=[f'http://127.0.0.1:{provider.server_port}' for provider in (first,second)]
        workers=[Thread(target=server.serve_forever,daemon=True) for server in (first,second)]
        for server in workers:
            server.start()
        try:
            def launch(stage):
                return subprocess.run([sys.executable,'-B',__file__,'worker',tmp,stage,*bases],
                                      capture_output=True,text=True,timeout=18)
            stale=launch('stale')
            assert stale.returncode==0 and calls=={'first':0,'second':0}, stale.stderr
            result=launch('first')
            assert result.returncode!=0 and '503' in result.stderr, result.stderr
            assert calls=={'first':1,'second':1},calls
            resumed=launch('after_failure')
            assert resumed.returncode==23,(resumed.stdout,resumed.stderr)
            assert calls=={'first':1,'second':2},calls
            print(resumed.stdout,end='')
            delivered=launch('after_delivery')
            assert delivered.returncode==0 and calls=={'first':1,'second':2},delivered.stderr
            assert (scratch/'actual-writes.txt').read_text(encoding='utf-8').splitlines()==['write']
            print(delivered.stdout,end='')
            print(json.dumps({'distinct_endpoints':len(set(bases)),'model_request_counts':calls,
                'stale_plan_blocked':True,'physical_file_writes':1,'test': 'fake HTTP models'}),flush=True)
            verify_interrupt(scratch)
        finally:
            for server in (first,second):
                server.shutdown()
            for server in workers:
                server.join()

if __name__=='__main__':
    if sys.argv[1:2]==['worker']:
        worker(Path(sys.argv[2]),sys.argv[3],sys.argv[4:])
    else:
        run()
