"""Gas watcher: no network, no key. The RPC is replaced by a function."""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("semak_gas", ROOT / "skrip" / "semak_gas.py")
gas = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gas)

ADDRESS = "0x" + "ab" * 20


def fake(balances, chain=gas.SEPOLIA):
    """balances: url -> wei, or None for an endpoint that is down."""
    def call(url, method, params, timeout):
        if balances[url] is None:
            raise OSError("down")
        return chain if method == "eth_chainId" else balances[url]
    return call


class GasWatcher(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.marker = self.dir / "state" / "gas.txt"
        self.cfg = {"chain_id": gas.SEPOLIA, "wallet_network_key": "evm-sepolia", "rpc": ["a", "b", "c"],
                    "rpc_timeout_s": 1, "min_zero_readings": 2, "gas_marker": "unused"}

    def run_with(self, a, b, c, **kw):
        return gas.run(self.cfg, ADDRESS, self.marker, fake({"a": a, "b": b, "c": c}, **kw))

    def test_one_endpoint_with_a_balance_is_enough(self):
        code, _, changed = self.run_with(0, None, 5)
        self.assertEqual((code, changed), (0, True))
        self.assertIn("balance_wei=5", self.marker.read_text())
        self.assertEqual(list(self.marker.parent.iterdir()), [self.marker])

    def test_agreed_zero_removes_the_marker(self):
        self.run_with(7, 7, 7)
        self.assertEqual(self.run_with(0, 0, None)[0::2], (1, True))
        self.assertFalse(self.marker.exists())

    def test_single_zero_keeps_the_marker(self):
        self.run_with(7, 7, 7)
        self.assertEqual(self.run_with(0, None, None)[0], 2)
        self.assertTrue(self.marker.exists())

    def test_balance_on_another_chain_does_not_count(self):
        self.assertEqual(self.run_with(9, 9, 9, chain=1)[0], 2)
        self.assertFalse(self.marker.exists())

    def write(self, name, data):
        path = self.dir / name
        path.write_text(json.dumps(data))
        return str(path)

    def test_config_for_another_chain_is_refused(self):
        config = self.write("cfg.json", {**self.cfg, "chain_id": 1})
        wallet = self.write("w.json", {"dompet": [{"rangkaian": ["evm-sepolia"], "alamat": ADDRESS}]})
        argv = ["--wallet-file", wallet, "--config", config, "--marker", str(self.marker)]
        self.assertEqual(gas.main(argv, fake({"a": 5, "b": 5, "c": 5})), 2)
        self.assertFalse(self.marker.exists())

    def test_scheduled_run_is_quiet_while_waiting(self):
        config = self.write("cfg.json", self.cfg)
        wallet = self.write("w.json", {"dompet": [{"rangkaian": ["evm-sepolia"], "alamat": ADDRESS}]})
        argv = ["--wallet-file", wallet, "--config", config, "--marker", str(self.marker)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(gas.main([*argv, "--on-change"], fake({"a": 0, "b": 0, "c": 0})), 0)
        self.assertEqual(out.getvalue(), "")
        with contextlib.redirect_stdout(out):
            self.assertEqual(gas.main(argv, fake({"a": 0, "b": 0, "c": 0})), 1)
        self.assertIn("no gas yet", out.getvalue())

    def test_wallet_without_a_sepolia_address_is_refused(self):
        wallet = self.write("w.json", {"dompet": [{"rangkaian": ["base"], "alamat": ADDRESS}]})
        with self.assertRaises(gas.Refused):
            gas.wallet_address(wallet, "evm-sepolia")

    def test_shipped_config_is_accepted(self):
        cfg = gas.load_config(ROOT / "config" / "rantaian.json")
        self.assertGreaterEqual(len(cfg["rpc"]), cfg["min_zero_readings"])


if __name__ == "__main__":
    unittest.main()
