import unittest

from cable import Identity, TunnelError
from cable.tunnel import ACCEPT_SIZE, OFFER_SIZE, SIGNATURE_SIZE, Offer, answer


def handshake():
    alice, bob = Identity(), Identity()
    offer = Offer(alice)
    bob_session, accept = answer(bob, offer.payload)
    alice_session = offer.complete(accept)
    return alice, bob, alice_session, bob_session


def flip(data: bytes, index: int) -> bytes:
    return data[:index] + bytes([data[index] ^ 1]) + data[index + 1 :]


class TunnelTest(unittest.TestCase):
    def test_handshake_sizes(self):
        offer = Offer(Identity())
        _, accept = answer(Identity(), offer.payload)
        self.assertEqual(len(offer.payload), OFFER_SIZE)
        self.assertEqual(len(accept), ACCEPT_SIZE)

    def test_both_sides_see_each_other(self):
        alice, bob, alice_session, bob_session = handshake()
        self.assertEqual(alice_session.peer_fingerprint, bob.fingerprint)
        self.assertEqual(bob_session.peer_fingerprint, alice.fingerprint)

    def test_messages_flow_both_ways(self):
        _, _, alice_session, bob_session = handshake()
        self.assertEqual(bob_session.open(alice_session.seal(b"hi bob")), b"hi bob")
        self.assertEqual(alice_session.open(bob_session.seal(b"hi alice")), b"hi alice")
        self.assertEqual(bob_session.open(alice_session.seal(b"")), b"")

    def test_directions_use_different_keys(self):
        _, _, alice_session, _ = handshake()
        with self.assertRaises(TunnelError):
            alice_session.open(alice_session.seal(b"echo"))

    def test_replay_is_rejected(self):
        _, _, alice_session, bob_session = handshake()
        sealed = alice_session.seal(b"once")
        bob_session.open(sealed)
        with self.assertRaises(TunnelError):
            bob_session.open(sealed)

    def test_gap_is_allowed_but_not_going_back(self):
        _, _, alice_session, bob_session = handshake()
        first = alice_session.seal(b"1")
        second = alice_session.seal(b"2")
        self.assertEqual(bob_session.open(second), b"2")
        with self.assertRaises(TunnelError):
            bob_session.open(first)

    def test_tampering_is_detected(self):
        _, _, alice_session, bob_session = handshake()
        sealed = alice_session.seal(b"secret")
        for index in (0, 1, 8, 9, len(sealed) - 1):
            with self.subTest(index=index), self.assertRaises(TunnelError):
                bob_session.open(flip(sealed, index))

    def test_forged_offer_is_rejected(self):
        offer = Offer(Identity())
        with self.assertRaises(TunnelError):
            answer(Identity(), flip(offer.payload, 2000))

    def test_swapped_identity_is_rejected(self):
        offer = Offer(Identity())
        mallory = Identity()
        forged = offer.payload[:1] + mallory.public + offer.payload[1 + len(mallory.public) :]
        with self.assertRaises(TunnelError):
            answer(Identity(), forged)

    def test_accept_for_another_offer_is_rejected(self):
        alice = Identity()
        first, second = Offer(alice), Offer(alice)
        _, accept = answer(Identity(), first.payload)
        with self.assertRaises(TunnelError):
            second.complete(accept)

    def test_forged_accept_is_rejected(self):
        offer = Offer(Identity())
        _, accept = answer(Identity(), offer.payload)
        with self.assertRaises(TunnelError):
            offer.complete(flip(accept, len(accept) - SIGNATURE_SIZE - 1))

    def test_malformed_handshake_is_rejected(self):
        with self.assertRaises(TunnelError):
            answer(Identity(), b"\x01short")
        with self.assertRaises(TunnelError):
            Offer(Identity()).complete(b"")


if __name__ == "__main__":
    unittest.main()
