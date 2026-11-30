import io
import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch

from orchestrator import harness_gateway as gateway


class HarnessPilotGatewayTests(unittest.TestCase):
    def test_continuation_has_the_same_transport_timeout_as_initial_writing(self):
        endpoint_reply = {"choices":[{"message":{"content":"complete suffix"},"finish_reason":"stop"}]}
        with tempfile.TemporaryDirectory() as temp, patch.object(
                gateway, "open_api", side_effect=lambda *args, **kwargs:
                io.BytesIO(json.dumps(endpoint_reply).encode("utf-8"))) as request:
            destination = pathlib.Path(temp)
            for phase in ("coherent-implementation", "coherent-continuation", "quality-review"):
                result = gateway._ask("inkling-fast", "role", "input", destination, phase, 32768)
                self.assertEqual(result["finish"], "stop")
        self.assertEqual([call.kwargs["timeout"] for call in request.call_args_list], [900, 900, 360])
        self.assertTrue(request.call_args_list[0].args[2]["chat_template_kwargs"]["enable_thinking"])
        self.assertFalse(request.call_args_list[1].args[2]["chat_template_kwargs"]["enable_thinking"])

    def test_continuation_checks_a_returned_standalone_html_without_duplicating_the_prefix(self):
        answer = {"finish":"length", "text":"<!doctype html>\n<html><body>\n<div>interrupted"}
        complete = "<!doctype html>\n<html><body>complete document</body></html>"
        repaired = {"finish":"stop", "text":"</body>\n</html>\x60\x60\x60html\n" + complete + "\n\x60\x60\x60"}
        result = gateway.parallel_work.continue_artifact(answer, "Write answer.html",
            {"path":"answer.html", "interface":"standalone document"}, "inkling-fast",
            lambda *_args: repaired, None, lambda _message:None)
        self.assertEqual(result["text"].strip(), complete)

    def test_quality_review_supplies_exact_source_alongside_visual_evidence(self):
        artifact = "<canvas></canvas><script>const c = document.querySelector('canvas');</script>"
        path = "F:/reports/early.png"
        frame = {"type":"image_url", "image_url":{"url":"data:image/png;base64,example"}}
        criterion = {"requirement":"Use a canvas", "evidence":"point"}
        state = {"task":"The brief", "sha256":gateway.parallel_work.digest(artifact),
                 "plan":{"path":"answer.html", "quality_criteria":[criterion]},
                 "report":{"checks":[{"stage":"runtime", "failures":[]} ]}}
        models = tuple(gateway.PORTS)
        replies = dict.fromkeys(models, {"finish":"stop", "text":"Q1 PASS E2: source contains a canvas"})
        with patch.object(gateway,"QUALITY_ROLE","Review the artifact",create=True), \
                patch.object(gateway,"dual_phase",return_value=replies) as phase, \
                patch.object(gateway,"quality_verdict",return_value={"fix":False},create=True) as verdict:
            result = gateway.review_quality(state,models,[frame],[path],artifact,None,lambda _message:None)
        self.assertEqual(result, [{"fix":False}] * 2)
        for observation in phase.call_args.args[1].values():
            self.assertEqual(observation[1:], [frame])
            self.assertIn("E2 Exact checked source for answer.html", observation[0]["text"])
            self.assertIn(artifact, observation[0]["text"])
        self.assertEqual(verdict.call_args.args[-1], 2)
