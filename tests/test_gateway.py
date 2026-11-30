import http.server
import io
import json
import pathlib
import sys
import tempfile
import threading
import unittest
import urllib.request
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "orchestrator"))
import gateway


class UniversalGatewayTests(unittest.TestCase):
    def test_peer_reviews_overwritten_file_after_harness_context_refresh(self):
        user = {"role": "user", "content": "Update the project file"}
        args = {"file_path": "notes.md", "content": "updated content"}
        write = {"role": "assistant", "tool_calls": [{
            "id": "overwritten", "function": {"name": "write", "arguments": json.dumps(args)},
        }]}
        receipt = {"role": "tool", "tool_call_id": "overwritten",
                   "content": "<path>notes.md</path>\n<type>file</type>\n<content>\nUpdated file\n</content>"}
        refresh = {"role": "user", "content": "Time sampled while preparing turn 1, step 8: 2026-11-30T19:40:19+03:00\n"
                   "Browser time zone for this request: Europe/Moscow.\nElapsed since the preceding step context: 15m 13s."}
        registry = {"role": "developer", "content": "Tool registry changed"}
        with patch.object(gateway, "WORKFLOW", "peer-review"):
            event, task, evidence = gateway.event_for([user, write, receipt, refresh, registry])
            self.assertEqual((event, task), ("artifact_review", user["content"]))
            self.assertEqual(json.loads(evidence[0]["content"])["input"], args)
            next_task = {"role": "user", "content": "Start a separate task"}
            self.assertIsNone(gateway.event_for([user, write, receipt, refresh, registry, next_task])[0])

    def test_peer_calls_for_help_on_second_failure_until_progress(self):
        user = {"role":"user", "content":"Run a local tool"}

        def failure(call_id):
            return [{"role":"assistant", "tool_calls":[{"id":call_id,"function":{"name":"pwsh",
                     "arguments":json.dumps({"command":f"check {call_id}"})}}]},
                    {"role":"tool", "tool_call_id":call_id, "content":"Encoding error\n[exit code: 1]"}]

        success = [{"role":"assistant", "tool_calls":[{"id":"write","function":{"name":"write",
                    "arguments":json.dumps({"file_path":"a.txt","content":"fixed"})}}]},
                   {"role":"tool", "tool_call_id":"write", "content":"<path>a.txt</path>\nCreated file"}]
        with patch.object(gateway,"WORKFLOW","peer-review"):
            self.assertIsNone(gateway.event_for([user,*failure("first")])[0])
            event, _, evidence = gateway.event_for([user,*failure("first"),*failure("second")])
            self.assertEqual(event,"help_review")
            self.assertEqual(len(evidence),2)
            self.assertIn("first",evidence[0]["content"])
            self.assertIsNone(gateway.event_for([user,*failure("first"),*failure("second"),*failure("third")])[0])
            self.assertIsNone(gateway.event_for([user,*failure("first"),*success,*failure("second")])[0])

    def test_peer_reviews_first_plan_and_each_successful_file_in_the_batch(self):
        user = {"role":"user", "content":"Produce two related files"}
        todos = {"todos":[{"content":"Prepare files and run checks", "status":"in_progress"}]}

        def call(call_id, name, arguments):
            return {"id":call_id, "function":{"name":name,"arguments":json.dumps(arguments)}}

        plan_call = {"role":"assistant", "tool_calls":[call("plan","todo_write",todos)]}
        plan_receipt = {"role":"tool", "tool_call_id":"plan", "content":"Updated todo list: 0 pending, 1 in progress, 0 completed."}
        writes = {"role":"assistant", "tool_calls":[call(name,"write",{"file_path":name,"content":content})
                  for name,content in (("a.txt","first"),("b.md","second"),("failed.txt","invalid"))]}
        receipts = [{"role":"tool", "tool_call_id":name, "isError":name=="failed.txt",
                     "content":f"<path>{name}</path>\n<type>file</type>\n<content>Created file</content>"}
                    for name in ("a.txt","b.md","failed.txt")]
        with patch.object(gateway,"WORKFLOW","peer-review"):
            self.assertIsNone(gateway.event_for([user])[0])
            self.assertEqual(gateway.event_for([user,plan_call,plan_receipt])[0],"plan_review")
            history = [user,plan_call,plan_receipt,writes,*receipts]
            event, _, evidence = gateway.event_for(history)
            self.assertEqual(event,"artifact_review")
            self.assertEqual([json.loads(message["content"])["input"]["content"] for message in evidence],
                             ["first","second"])
            next_todo = {"role":"assistant", "tool_calls":[call("update","todo_write",todos)]}
            self.assertIsNone(gateway.event_for([*history,next_todo,{**plan_receipt,"tool_call_id":"update"}])[0])

    def test_peer_reviews_text_tests_and_declared_program_outputs(self):
        user = {"role":"user", "content":"Generate and verify a file"}
        unittest_report = {"role":"tool", "content":"[stderr]\nRan 15 tests in 0.044s\n\nOK\n"}
        produced_report = {"role":"tool", "content":json.dumps({"status":"pass", "checks":[],
                                                                "generated_files":["generated.txt"]})}
        read = {"role":"assistant", "tool_calls":[{"id":"read","function":{"name":"read"}}]}
        result = {"role":"tool", "tool_call_id":"read", "content":"<path>C:/work/generated.txt</path>\nactual output"}
        with patch.object(gateway,"WORKFLOW","peer-review"):
            self.assertEqual(gateway.event_for([user,unittest_report])[0],"verification_review")
            self.assertEqual(gateway.event_for([user,produced_report,read,result]),("artifact_review",user["content"],[result]))

    def test_peer_review_waits_for_checker_and_then_uses_the_returned_frames(self):
        frame = {"type":"image_url", "image_url":{"url":"data:image/png;base64,AAAA"}}
        user = {"role":"user", "content":"C:/workspace/brief.md"}
        brief = {"role":"tool", "content":"<path>brief.md</path><type>file</type>\nCheck the final frame."}
        reference = {"role":"tool", "content":[frame]}
        check = {"role":"tool", "content":json.dumps({"status":"pass", "checks":[{"path":"result.png"}]})}
        frame_read = {"role":"assistant", "content":"", "tool_calls":[{"function":{"name":"read_image"}}]}
        with patch.object(gateway, "WORKFLOW", "peer-review"):
            self.assertIsNone(gateway.event_for([user, brief, reference])[0])
            self.assertIsNone(gateway.event_for([user, brief, reference, check])[0])
            event, task, evidence = gateway.event_for([user, brief, reference, check, frame_read, reference])
        self.assertEqual(event, "visual_review")
        self.assertIn("Check the final frame.", task)
        self.assertEqual(evidence, [check, reference])

    def test_peer_review_sends_text_checks_only_to_bonsai_at_medium_effort(self):
        report = {"role":"tool", "content":json.dumps({"status":"fail", "checks":[{"missing":1}]})}
        with tempfile.TemporaryDirectory() as directory, patch.object(gateway, "WORKFLOW", "peer-review"), \
                patch.object(gateway, "open_api", return_value=io.BytesIO(json.dumps(
                    {"choices":[{"message":{"content":""},"finish_reason":"stop"}]}).encode())) as backend:
            event, task, evidence = gateway.event_for([{"role":"user", "content":"Check data"}, report])
            self.assertEqual(event, "verification_review")
            self.assertEqual(gateway.review_event(event, task, evidence, "", pathlib.Path(directory)), ("", True))
        model, _, body = backend.call_args.args
        self.assertEqual(model, gateway.SECONDARY)
        self.assertEqual(body["chat_template_kwargs"], {"enable_thinking":True, "reasoning_effort":"medium"})
        self.assertNotIn("max_tokens", body)

    def test_peer_stream_announces_review_before_author_continues(self):
        result = {"choices":[{"message":{"content":"Look at the missing row."},"finish_reason":"stop"}]}
        writer_stream = b'data: {"choices":[{"index":0,"delta":{"content":"Saved"}}]}\n\ndata: [DONE]\n\n'
        calls = []

        def backend(model, path, body, **kwargs):
            calls.append((model, body))
            return io.BytesIO(json.dumps(result).encode() if model == gateway.SECONDARY else writer_stream)

        body = {"model":gateway.MODEL, "stream":True, "messages":[
            {"role":"user", "content":"Check the result"},
            {"role":"tool", "content":json.dumps({"status":"fail", "checks":[{"missing":1}]})},
        ]}
        with tempfile.TemporaryDirectory() as directory, patch.object(gateway, "WORKFLOW", "peer-review"), \
                patch.object(gateway, "RUNS", pathlib.Path(directory)), patch.object(gateway, "open_api", backend), \
                http.server.ThreadingHTTPServer(("127.0.0.1", 0), gateway.Handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                endpoint = f"http://127.0.0.1:{server.server_port}/v1/chat/completions"
                with urllib.request.urlopen(urllib.request.Request(endpoint, data=json.dumps(body).encode()), timeout=3) as response:
                    stream = response.read().decode()
            finally:
                server.shutdown()
                worker.join()
        self.assertLess(stream.index("Bonsai · проверяет отчёт"), stream.index("Inkling · продолжает работу"))
        self.assertLess(stream.index("Inkling · продолжает работу"), stream.index('"Saved"'))
        self.assertEqual([model for model, _ in calls], [gateway.SECONDARY, gateway.PRIMARY])
        forwarded = calls[1][1]
        self.assertEqual(forwarded["messages"][1:-1], body["messages"])
        self.assertEqual(forwarded["messages"][-1], {
            "role": "user", "content": "Independent reviewer notes\n\nLook at the missing row.",
        })
        self.assertEqual(forwarded["chat_template_kwargs"], {"enable_thinking": True, "reasoning_effort": 0.7})
        self.assertNotIn("Bonsai · проверяет", json.dumps(forwarded, ensure_ascii=False))

    def test_peer_review_keeps_the_same_history_prefix(self):
        messages = [
            {"role": "user", "content": "Check the latest frame"},
            {"role": "assistant", "tool_calls": [{"id": "frame", "function": {"name": "read_image"}}]},
            {"role": "tool", "tool_call_id": "frame", "content": "Rendered frame"},
            {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]},
        ]
        with patch.object(gateway, "WORKFLOW", "peer-review"):
            without_review = gateway.writer_messages(messages, "", "", "")
            first_review = gateway.writer_messages(messages, "", "", "Look at the background.")
            second_review = gateway.writer_messages(messages, "", "", "Review the foreground.")

        self.assertEqual(without_review[1:], messages)
        self.assertEqual(first_review[:-1], without_review)
        self.assertEqual(second_review[:-1], without_review)
        self.assertNotEqual(first_review[-1], second_review[-1])

    def test_filter_only_removes_nested_agent_tools(self):
        body = {"tools":[{"type":"function","function":{"name":name}}
                         for name in ("subagent", "read", "browser_check")],
                "tool_choice":{"type":"function","function":{"name":"subagent"}}}
        gateway.filter_nested_agent_tools(body)
        self.assertEqual([tool["function"]["name"] for tool in body["tools"]], ["read", "browser_check"])
        self.assertNotIn("tool_choice", body)

    def test_file_prompt_is_read_before_planning(self):
        for path in ("C:/workspace/brief.txt", "/tmp/brief.md"):
            user = {"role": "user", "content": path}
            self.assertIsNone(gateway.event_for([user])[0])
            read = {"role": "tool", "content": f"<path>{path}</path>\n<type>file</type>\nRequirements"}
            self.assertEqual(gateway.event_for([user, read])[0], "design")

    def test_previous_chat_work_survives_a_short_followup(self):
        history = [
            {"role": "user", "content": "Generate a table from the evidence."},
            {"role": "tool", "content": "<path>/tmp/result.csv</path><type>file</type>"},
            {"role": "assistant", "content": "Exported the table."},
            {"role": "user", "content": "A row is missing."},
        ]
        context = gateway.conversation_context(history)
        self.assertIn("/tmp/result.csv", context)
        self.assertIn("Exported the table", context)
        self.assertNotIn("A row is missing", context)

    def test_failing_tool_check_goes_to_both_models(self):
        report = {"status": "fail", "checks": [{"failures": ["One row is missing"]}]}
        messages = [{"role": "user", "content": "Check the report"},
                    {"role": "tool", "content": json.dumps(report)}]
        event, task, evidence = gateway.event_for(messages)
        self.assertEqual(event, "verification_review")
        returned = {model: {"text": "Check the missing row."} for model in gateway.PORTS}
        with patch.object(gateway, "dual_phase", return_value=returned) as call:
            _, degraded = gateway.review_event(event, task, evidence, "", None)
        self.assertFalse(degraded)
        material = call.call_args.args[1]
        self.assertEqual(set(material), set(gateway.PORTS))
        self.assertTrue(all("One row is missing" in item for item in material.values()))

    def test_grouped_image_result_goes_to_both_models(self):
        frame = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}
        messages = [{"role": "user", "content": "Review this artifact"},
                    {"role": "tool", "content": "rendered"},
                    {"role": "assistant", "content": "I have processed the tool results."},
                    {"role": "user", "content": [frame]}]
        event, task, evidence = gateway.event_for(messages)
        self.assertEqual(event, "visual_review")
        self.assertEqual(task, "Review this artifact")
        self.assertEqual(gateway.images(evidence), [frame])
        returned = {model: {"text": "Checked the artifact."} for model in gateway.PORTS}
        with patch.object(gateway, "dual_phase", return_value=returned) as call:
            gateway.review_event(event, task, evidence, "", None)
        self.assertEqual({model: parts[1] for model, parts in call.call_args.args[1].items()},
                         {model: frame for model in gateway.PORTS})

    def test_http_passes_the_client_tools_to_the_writer(self):
        backend_response = {"choices": [{"message": {"content": "Result"}}]}
        message = {"role": "user", "content": "Check this calculation."}
        tool = {"type": "function", "function": {"name": "calculate"}}
        body = {"model": gateway.MODEL, "messages": [message], "tools": [tool]}
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(gateway, "RUNS", pathlib.Path(directory)), \
                patch.object(gateway, "review_event", return_value=("Two independent reviews", False)), \
                patch.object(gateway, "open_api",
                             return_value=io.BytesIO(json.dumps(backend_response).encode())) as backend, \
                http.server.ThreadingHTTPServer(("127.0.0.1", 0), gateway.Handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                endpoint = f"http://127.0.0.1:{server.server_port}/v1/chat/completions"
                request = urllib.request.Request(endpoint, data=json.dumps(body).encode())
                with urllib.request.urlopen(request, timeout=2) as response:
                    self.assertEqual(json.load(response)["model"], gateway.MODEL)
                forwarded = backend.call_args.args[2]
                self.assertEqual(forwarded["tools"], [tool])
                self.assertIn("Two independent reviews", forwarded["messages"][0]["content"])
            finally:
                server.shutdown()
                worker.join()


if __name__ == "__main__":
    unittest.main()
