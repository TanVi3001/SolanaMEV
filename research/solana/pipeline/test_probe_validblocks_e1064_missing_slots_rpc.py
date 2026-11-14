"""Offline tests for the bounded public getBlocks cross-check."""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

import probe_validblocks_e1064_missing_slots_rpc as probe


class RpcBlockPresenceProbeTests(unittest.TestCase):
    def test_getblocks_uses_finalized_inclusive_range_and_validates_result(self) -> None:
        response_data = {
            "jsonrpc": "2.0",
            "id": "solmev-e1064-missing-slots",
            "result": [probe.START_SLOT, probe.START_SLOT + 2],
        }
        body = json.dumps(response_data).encode("utf-8")

        class Response:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_: object) -> None:
                return None

            def read(self, limit: int) -> bytes:
                return body[:limit]

        seen: dict[str, object] = {}

        def fake_open(request, *, timeout):
            seen["method"] = request.get_method()
            seen["url"] = request.full_url
            seen["body"] = json.loads(request.data)
            seen["timeout"] = timeout
            return Response()

        with patch.object(probe.urllib.request, "urlopen", side_effect=fake_open):
            slots, raw, request_text = probe.fetch_confirmed_blocks(probe.START_SLOT, probe.START_SLOT + 3)
        self.assertEqual(slots, [probe.START_SLOT, probe.START_SLOT + 2])
        self.assertEqual(raw, body)
        self.assertEqual(seen["method"], "POST")
        self.assertEqual(seen["url"], probe.RPC_URL)
        self.assertEqual(seen["body"]["method"], "getBlocks")
        self.assertEqual(seen["body"]["params"], [probe.START_SLOT, probe.START_SLOT + 3, {"commitment": "finalized"}])
        self.assertEqual(json.loads(request_text), seen["body"])

    def test_duplicate_or_out_of_range_rpc_result_is_rejected(self) -> None:
        for result in ([probe.START_SLOT, probe.START_SLOT], [probe.END_SLOT_EXCLUSIVE]):
            response_data = {"jsonrpc": "2.0", "id": "solmev-e1064-missing-slots", "result": result}
            body = json.dumps(response_data).encode("utf-8")

            class Response:
                status = 200
                def __enter__(self): return self
                def __exit__(self, *_: object) -> None: return None
                def read(self, limit: int) -> bytes: return body[:limit]

            with patch.object(probe.urllib.request, "urlopen", return_value=Response()):
                with self.assertRaises(probe.ProbeError):
                    probe.fetch_confirmed_blocks(probe.START_SLOT, probe.START_SLOT + 1)

    def test_json_rpc_error_and_oversized_span_fail_before_acceptance(self) -> None:
        body = json.dumps({
            "jsonrpc": "2.0", "id": "solmev-e1064-missing-slots",
            "error": {"code": -32011, "message": "historical data unavailable"},
        }).encode("utf-8")

        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *_: object) -> None: return None
            def read(self, limit: int) -> bytes: return body[:limit]

        with patch.object(probe.urllib.request, "urlopen", return_value=Response()):
            with self.assertRaisesRegex(probe.ProbeError, "JSON-RPC error"):
                probe.fetch_confirmed_blocks(probe.START_SLOT, probe.START_SLOT + 1)

        with self.assertRaisesRegex(probe.ProbeError, "outside e1064"):
            probe.fetch_confirmed_blocks(probe.START_SLOT, probe.END_SLOT_EXCLUSIVE)


if __name__ == "__main__":
    unittest.main()
