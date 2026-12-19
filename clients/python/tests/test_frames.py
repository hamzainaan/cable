import unittest

from cable import ProtocolError
from cable.frames import Kind, encode, hello, ping, send, split_address, valid_name


class FramesTest(unittest.TestCase):
    def test_hello(self):
        self.assertEqual(hello("alice"), b"\x00\x00\x00\x07\x01\x01alice")

    def test_send(self):
        self.assertEqual(send("bob", b"\xaa"), b"\x00\x00\x00\x06\x02\x03bob\xaa")

    def test_ping(self):
        self.assertEqual(ping(), b"\x00\x00\x00\x01\x03")

    def test_encode(self):
        self.assertEqual(encode(Kind.READY), b"\x00\x00\x00\x01\x81")

    def test_names(self):
        self.assertTrue(valid_name("a.b_c-9"))
        for name in ("", "Alice", "al ice", "ä", "a" * 33):
            with self.subTest(name=name):
                self.assertFalse(valid_name(name))
                with self.assertRaises(ValueError):
                    send(name, b"")

    def test_payload_limit(self):
        send("bob", bytes(65536))
        with self.assertRaises(ValueError):
            send("bob", bytes(65537))

    def test_split_address(self):
        self.assertEqual(split_address(b"\x05alicedata"), ("alice", b"data"))
        with self.assertRaises(ProtocolError):
            split_address(b"\x05ALICE")


if __name__ == "__main__":
    unittest.main()
