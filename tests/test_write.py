import io
import json
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from pomona import cli, service
from pomona.volumes import VolumeInfo


class WriteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enter(patch.object(service, "LOG_DIR", tmp.name))
        self.enter(patch.object(service.Config, "load"))
        self.manager = service.Manager()
        self.info = VolumeInfo("apfs:7cbff759-acd7-414c-9fc8-7a21bde5eca8", "apfs", "Test",
                               r"\\.\PhysicalDrive2", "USB disk", 1048576, 33554432)
        self.key = self.info.key
        self.manager.volumes[self.key] = self.info
        self.readonly = MagicMock()
        self.readonly.poll.return_value = None
        self.manager.mounts[self.key] = service.Mount(self.readonly, "M")
        self.admin = self.enter(patch.object(service, "admin_client", return_value=True))
        self.enter(patch.object(service, "writer_path")).return_value.is_file.return_value = True
        self.start = self.enter(patch("pomona.writer.subprocess.Popen"))
        self.proc = self.start.return_value
        self.proc.poll.return_value = None
        self.proc.stdin = io.BytesIO()
        self.proc.stdout = io.BytesIO(b"READY\n")

    def enter(self, mock):
        self.addCleanup(mock.stop)
        return mock.start()

    def request(self, cmd, **kw):
        return self.manager.handle(dict(cmd=cmd, key=self.key, **kw), pipe=42)

    def test_refuse_untrusted_client_and_hfs(self):
        self.admin.return_value = False
        self.assertFalse(self.request("write", admin=True)["ok"])
        self.admin.assert_called_once_with(42)
        self.admin.return_value = True
        self.info.fstype = "hfs"
        self.assertFalse(self.request("write")["ok"])
        self.readonly.terminate.assert_not_called()
        self.start.assert_not_called()

    def test_only_service_identity_and_private_pipe_password(self):
        self.info.locked = True
        self.manager.session_pw[self.key] = "secret"
        self.assertTrue(self.request("write", device="wrong.img", letter="D", password="wrong")["ok"])
        self.readonly.terminate.assert_called_once()
        self.assertNotIn("secret", str(self.start.call_args))
        self.assertEqual(json.loads(self.proc.stdin.getvalue()), {
            "Source": self.info.device, "VolumeId": self.key[5:], "Offset": 1048576,
            "Length": 33554432, "Letter": "M", "Password": "secret"})
        self.manager.mounts[self.key].reader.join()
        self.assertEqual(self.manager.status()[0]["state"], "writable")
        self.assertFalse(self.request("set", letter="X")["ok"])
        self.assertFalse(self.request("write")["ok"])
        self.assertEqual(self.request("unmount")["volumes"][0]["state"], "saving")
        self.assertTrue(self.proc.stdin.closed)
        self.proc.terminate.assert_not_called()
        self.proc.kill.assert_not_called()
        self.proc.poll.return_value = self.proc.returncode = 0
        self.manager.reconcile()
        self.assertEqual(self.manager.status()[0]["state"], "unmounted")
        self.assertNotIn("write", str(self.manager.cfg.data))
        self.start.assert_called_once()

    def test_failure_never_retries_or_falls_back_silently(self):
        self.proc.stdout = io.BytesIO(b"ERROR Snapshots present\n")
        self.request("write")
        self.proc.poll.return_value = self.proc.returncode = 1
        with self.assertLogs(service.log, "ERROR"):
            self.manager.reconcile()
        self.manager.reconcile()
        status = self.manager.status()[0]
        self.assertEqual(status["state"], "error")
        self.assertEqual(status["error"], "Snapshots present")
        self.start.assert_called_once()

    def test_gui_write_needs_no_second_confirmation(self):
        status = {"volumes": [dict(self.manager.status()[0], state="mounted")]}
        with patch("pomona.ipc.call", side_effect=[status, {"ok": True}]) as call, \
                patch("ctypes.windll", create=True) as dll, patch("builtins.input") as prompt:
            self.assertEqual(cli.main(["write", self.key, "--dialog"]), 0)
            call.assert_called_with("write", key=self.key)
            dll.user32.MessageBoxW.assert_not_called()
            prompt.assert_not_called()

    def test_piped_confirmation_sends_only_the_selected_key(self):
        status = {"volumes": [dict(self.manager.status()[0], state="mounted")]}
        with patch("pomona.ipc.call", side_effect=[status, {"ok": True}]) as call, \
                patch("sys.stdin", io.StringIO("WRITE\n")), patch("sys.stdout", io.StringIO()):
            self.assertEqual(cli.main(["write", self.key]), 0)
            call.assert_called_with("write", key=self.key)

    def test_cli_rejects_partial_key_and_cancel(self):
        with patch("pomona.ipc.call", return_value={"volumes": [dict(self.manager.status()[0], state="mounted")]}) as call:
            with self.assertRaises(SystemExit):
                cli.main(["write", "Test"])
            with patch("builtins.input", return_value="no"):
                self.assertEqual(cli.main(["write", self.key]), 1)
            self.assertEqual([c.args for c in call.call_args_list], [("status",), ("status",)])
