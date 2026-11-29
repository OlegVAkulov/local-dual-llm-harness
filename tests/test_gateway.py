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

    def test_sse_headers_and_keepalive_arrive_while_review_is_blocked(self):
        review_started = threading.Event()
        release_review = threading.Event()

        def slow_review(*_):
            review_started.set()
            if not release_review.wait(4):
                raise TimeoutError("The client did not receive the early stream")
            return "", False

        with tempfile.TemporaryDirectory() as directory, \
                patch.object(gateway, "RUNS", pathlib.Path(directory)), \
                patch.object(gateway, "review_event", side_effect=slow_review), \
                patch.object(gateway, "open_api", return_value=io.BytesIO(b"data: [DONE]\n\n")), \
                http.server.ThreadingHTTPServer(("127.0.0.1", 0), gateway.Handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                endpoint = f"http://127.0.0.1:{server.server_port}/v1/chat/completions"
                body = {"model":gateway.MODEL,"stream":True,
                        "messages":[{"role":"user","content":"Review a deliverable"}]}
                request = urllib.request.Request(endpoint, data=json.dumps(body).encode())
                with urllib.request.urlopen(request, timeout=2) as response:
                    self.assertTrue(review_started.wait(2))
                    self.assertEqual(response.headers.get_content_type(), "text/event-stream")
                    self.assertEqual(response.readline(), b": keepalive\n")
                    self.assertFalse(release_review.is_set())
                    release_review.set()
                    self.assertIn(b"data: [DONE]", response.read())
            finally:
                release_review.set()
                server.shutdown()
                worker.join()


if __name__ == "__main__":
    unittest.main()
