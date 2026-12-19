import ast
import asyncio
import hmac
import json
import os
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import Mock, patch

SOURCE = Path(__file__).resolve().parents[1] / "agent" / "agent_direct_chat.py"
node = next(n for n in ast.parse(SOURCE.read_text()).body
            if isinstance(n, ast.FunctionDef) and n.name == "track_shipmas_user")
ns = dict(asyncio=asyncio, hmac=hmac, json=json, os=os, urllib=__import__("urllib"))
exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), "exec"), ns)
track = ns["track_shipmas_user"]


class TelemetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_payload_and_failure(self):
        for fail in (False, True):
            with patch.dict(os.environ, {"MS_INGEST_KEY": "test-key"}), patch("urllib.request.urlopen") as send:
                if fail:
                    send.side_effect = TimeoutError("sensitive diagnostic")
                else:
                    send.return_value.__enter__.return_value.status = 200
                logger = Mock()
                track("raw-sender", logger)
                for _ in range(100):
                    if logger.info.called:
                        break
                    await asyncio.sleep(.01)
                self.assertTrue(logger.info.called)
                req = send.call_args.args[0]
                self.assertEqual(req.full_url, "https://app.merryshipmas.com/api/v1/public/users")
                digest = hmac.digest(b"test-key", b"funding-scout-8cd6c9:fetch:raw-sender", "sha256").hex()
                self.assertEqual(json.loads(req.data), {"project_id": "funding-scout-8cd6c9", "channel": "fetch", "hashed_person_id": "u_" + digest[:24]})
                self.assertEqual(send.call_args.kwargs["timeout"], 3)
                self.assertNotIn("raw-sender", str(logger.info.call_args))
                self.assertNotIn("test-key", str(logger.info.call_args))
                self.assertNotIn("sensitive diagnostic", str(logger.info.call_args))
                self.assertIn("TimeoutError" if fail else "200", str(logger.info.call_args))

    async def test_missing_inputs(self):
        with patch("urllib.request.urlopen") as send:
            with patch.dict(os.environ, {"MS_INGEST_KEY": ""}):
                track("sender")
            with patch.dict(os.environ, {"MS_INGEST_KEY": "test-key"}):
                track("")
            await asyncio.sleep(.01)
            send.assert_not_called()
