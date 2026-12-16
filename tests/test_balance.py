"""v1.41: adres bakiyesi sorgulama (core/btcbalance + gui/balance). GERÇEK AĞ YOK — urlopen
taklit edilir. Yalnız genel test verisi."""
from tests import _env

import io
import json
import unittest
from unittest import mock

from core import btcbalance as BB

ADDR = "1DY4jQEcRqQSZiMVEP6ydBHt8mAJGa1yRg"
BECH = "bc1q3xqcfnp8d22y0evxhse8hx220kkpxgpglddkhl"


def _resp(funded, spent, tx, mfunded=0, mspent=0, mtx=0):
    body = json.dumps({"address": ADDR,
                       "chain_stats": {"funded_txo_sum": funded, "spent_txo_sum": spent,
                                       "tx_count": tx},
                       "mempool_stats": {"funded_txo_sum": mfunded, "spent_txo_sum": mspent,
                                         "tx_count": mtx}}).encode()
    return io.BytesIO(body)


class CoreTest(unittest.TestCase):
    def test_extract_addresses(self):
        txt = f"P2PKH: {ADDR}\nbech32: {BECH}\nçöp: 1111 0OIl bc1xyz 3 tane"
        self.assertEqual(BB.extract_addresses(txt), [ADDR, BECH])
        self.assertEqual(BB.extract_addresses("hiç adres yok"), [])

    def test_sat_to_btc(self):
        self.assertEqual(BB.sat_to_btc(5786232256), "57,86232256")
        self.assertEqual(BB.sat_to_btc(0), "0,00000000")
        self.assertEqual(BB.sat_to_btc(123), "0,00000123")

    def test_fetch_balance(self):
        with mock.patch("urllib.request.urlopen",
                        return_value=_cm(_resp(500000, 100000, 7, 2000, 0, 1))):
            d = BB.fetch_balance(ADDR, timeout=1)
        self.assertEqual(d["confirmed_sat"], 400000)
        self.assertEqual(d["received_sat"], 500000)
        self.assertEqual(d["tx_count"], 8)              # 7 + 1 mempool
        self.assertEqual(d["pending_sat"], 2000)
        self.assertEqual(d["source"], "mempool.space")

    def test_fallback_to_second_explorer(self):
        calls = []

        def fake(req, timeout=0):
            calls.append(req.full_url)
            if "mempool.space" in req.full_url:
                raise OSError("down")
            return _cm(_resp(300000, 0, 3))
        with mock.patch("urllib.request.urlopen", side_effect=fake):
            d = BB.fetch_balance(ADDR, timeout=1)
        self.assertEqual(d["source"], "blockstream.info")
        self.assertEqual(d["confirmed_sat"], 300000)
        self.assertEqual(len(calls), 2)

    def test_bad_json_200_falls_through(self):
        import io as _io
        def fake(req, timeout=0):
            if "mempool.space" in req.full_url:
                return _cm(_io.BytesIO(b'{"error":"rate limited"}'))   # 200 ama Esplora değil
            return _cm(_resp(777, 0, 1))
        with mock.patch("urllib.request.urlopen", side_effect=fake):
            d = BB.fetch_balance(ADDR, timeout=1)
        self.assertEqual(d["source"], "blockstream.info")    # bozuk JSON 0 sanılmadı
        self.assertEqual(d["confirmed_sat"], 777)

    def test_both_fail_raises(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("down")):
            with self.assertRaises(ValueError):
                BB.fetch_balance(ADDR, timeout=1)

    def test_invalid_address_not_queried(self):
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("ağ çağrılmamalı")):
            with self.assertRaises(ValueError):
                BB.fetch_balance("not-an-address")


class WindowTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()

    def test_addresses_from_text_derives_from_wif_and_hex(self):
        from gui.balance import addresses_from_text
        from core.ops import bitcoin as btc
        key1 = (1).to_bytes(32, "big")
        got = addresses_from_text(key1.hex())
        self.assertIn(btc.p2pkh_address(btc.pubkey_from_priv(key1, True)), got)
        self.assertIn(btc.p2pkh_address(btc.pubkey_from_priv(key1, False)), got)
        self.assertIn(btc.p2wpkh_address(btc.pubkey_from_priv(key1, True)), got)
        wif = btc.wif_encode(key1, True)
        self.assertIn(btc.p2pkh_address(btc.pubkey_from_priv(key1, True)),
                      addresses_from_text(wif))
        self.assertEqual(addresses_from_text(f"{ADDR} {BECH}"), [ADDR, BECH])

    def test_worker_fills_table(self):
        from gui.balance import BalanceDialog
        dlg = BalanceDialog(None)
        try:
            dlg.input.setPlainText(f"{ADDR}\n{BECH}")
            with mock.patch("urllib.request.urlopen",
                            return_value=None), \
                 mock.patch("core.btcbalance.fetch_balance",
                            side_effect=lambda a, **k: {"address": a, "confirmed_sat": 123000,
                                                        "received_sat": 123000, "tx_count": 2,
                                                        "pending_sat": 0, "source": "test"}):
                dlg._start()
                for _ in range(200):
                    _env.pump(20)
                    if dlg.worker is None:
                        break
            self.assertEqual(dlg.table.topLevelItemCount(), 2)
            self.assertEqual(dlg.table.topLevelItem(0).text(1), "0,00123000")
            self.assertIn("bakiyesi/bekleyeni olan: 2", dlg.status.text())
        finally:
            dlg.deleteLater()
            _env.pump(10)

    def test_pending_only_shown_distinctly(self):
        from gui.balance import BalanceDialog
        dlg = BalanceDialog(None)
        try:
            dlg.input.setPlainText(ADDR)
            with mock.patch("core.btcbalance.fetch_balance",
                            side_effect=lambda a, **k: {"address": a, "confirmed_sat": 0,
                                                        "received_sat": 0, "tx_count": 1,
                                                        "pending_sat": 500000, "source": "test"}):
                dlg._start()
                for _ in range(200):
                    _env.pump(20)
                    if dlg.worker is None:
                        break
            it = dlg.table.topLevelItem(0)
            self.assertEqual(it.text(1), "0,00000000")       # onaylı 0
            self.assertEqual(it.text(2), "0,00500000")       # bekleyen sütunu dolu
            self.assertIn("bekleyeni olan: 1", dlg.status.text())
        finally:
            dlg.deleteLater()
            _env.pump(10)

    def test_worker_marks_failures(self):
        from gui.balance import BalanceDialog
        dlg = BalanceDialog(None)
        try:
            dlg.input.setPlainText(ADDR)
            with mock.patch("core.btcbalance.fetch_balance",
                            side_effect=ValueError("ağ yok")):
                dlg._start()
                for _ in range(200):
                    _env.pump(20)
                    if dlg.worker is None:
                        break
            self.assertEqual(dlg.table.topLevelItem(0).text(1), "— hata —")
        finally:
            dlg.deleteLater()
            _env.pump(10)

    def test_empty_input_no_worker(self):
        from gui.balance import BalanceDialog
        dlg = BalanceDialog(None)
        try:
            dlg.input.setPlainText("adres yok burada")
            dlg._start()
            self.assertIsNone(dlg.worker)
            self.assertIn("bulunamadı", dlg.status.text())
        finally:
            dlg.deleteLater()
            _env.pump(10)


class MainWindowWiringTest(unittest.TestCase):
    def setUp(self):
        self.w = _env.make_window()

    def tearDown(self):
        _env.close_window(self.w)

    def test_check_balance_action_enabled_only_with_address(self):
        self.w.output.setPlainText(f"adres: {ADDR}")
        self.w._refresh_actions()
        self.assertTrue(self.w.act_check_balance.isEnabled())
        self.w.output.setPlainText("sıradan metin")
        self.w._refresh_actions()
        self.assertFalse(self.w.act_check_balance.isEnabled())

    def test_check_output_opens_balance_with_addresses(self):
        self.w.output.setPlainText(f"P2PKH: {ADDR}\nbech32: {BECH}")
        self.w._check_output_balance()
        dlg = self.w._balance_dlg
        try:
            self.assertIsNotNone(dlg)
            self.assertIn(ADDR, dlg.input.toPlainText())
            self.assertIn(BECH, dlg.input.toPlainText())
        finally:
            if dlg is not None:
                dlg.close()
            _env.pump(10)


class _cm:
    """urlopen bağlam yöneticisi taklidi."""
    def __init__(self, fp):
        self.fp = fp

    def __enter__(self):
        return self.fp

    def __exit__(self, *a):
        return False


if __name__ == "__main__":
    unittest.main()
