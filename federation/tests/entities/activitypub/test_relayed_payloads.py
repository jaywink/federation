"""
Payloads relayed by a server other than the actor's own.

The HTTP sender here is always mallory, whose own HTTP signature is valid. Each payload claims to come from
alice. A relayed payload must only be accepted if it carries a valid LD signature by alice herself, otherwise it
has to be fetched again from its origin. Fetching from the origin is mocked to fail, so a rejected payload
results in no entities.
"""
import copy
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock

import pytest
from Crypto.PublicKey import RSA

import federation.entities.activitypub.models as models
from federation.entities.activitypub.ldsigning import create_ld_signature
from federation.entities.activitypub.mappers import message_to_objects
from federation.entities.base import Accept, Post, Profile

ALICE = "https://alice.example/users/alice"
MALLORY = "https://mallory.example/users/mallory"

ALICE_KEY = RSA.generate(2048)
MALLORY_KEY = RSA.generate(2048)


def public_pem(key):
    return key.publickey().export_key().decode()


ALICE_PROFILE = SimpleNamespace(id=ALICE, public_key=public_pem(ALICE_KEY))
MALLORY_PROFILE = SimpleNamespace(id=MALLORY, public_key=public_pem(MALLORY_KEY))

CONTEXT = ["https://www.w3.org/ns/activitystreams", "https://w3id.org/security/v1"]
PUBLIC = "https://www.w3.org/ns/activitystreams#Public"

NOTE_ID = f"{ALICE}/statuses/1"

CREATE_NOTE = {
    "@context": CONTEXT,
    "id": f"{NOTE_ID}/activity",
    "type": "Create",
    "actor": ALICE,
    "published": "2026-11-21T07:00:00Z",
    "to": [PUBLIC],
    "object": {
        "id": NOTE_ID,
        "type": "Note",
        "published": "2026-11-21T07:00:00Z",
        "attributedTo": ALICE,
        "to": [PUBLIC],
        "content": "<p>alice never wrote this</p>",
    },
}

DELETE_NOTE = {
    "@context": CONTEXT,
    "id": f"{NOTE_ID}#delete",
    "type": "Delete",
    "actor": ALICE,
    "to": [PUBLIC],
    "object": {"id": NOTE_ID, "type": "Tombstone"},
}

DELETE_PERSON = {
    "@context": CONTEXT,
    "id": f"{ALICE}#delete",
    "type": "Delete",
    "actor": ALICE,
    "to": [PUBLIC],
    "object": ALICE,
}

UPDATE_PERSON = {
    "@context": CONTEXT,
    "id": f"{ALICE}#updates/1",
    "type": "Update",
    "actor": ALICE,
    "to": [PUBLIC],
    "object": {
        "id": ALICE,
        "type": "Person",
        "inbox": f"{ALICE}/inbox",
        "outbox": f"{ALICE}/outbox",
        "followers": f"{ALICE}/followers",
        "following": f"{ALICE}/following",
        "preferredUsername": "alice",
        "name": "HIJACKED NAME",
        "summary": "<p>forged bio</p>",
        "url": "https://alice.example/@alice",
        "publicKey": {
            "id": f"{ALICE}#main-key",
            "owner": ALICE,
            "publicKeyPem": public_pem(MALLORY_KEY),
        },
    },
}

FOLLOW = {
    "@context": CONTEXT,
    "id": f"{ALICE}#follows/1",
    "type": "Follow",
    "actor": ALICE,
    "object": "https://local.example/u/bob/",
}

UNDO_FOLLOW = {
    "@context": CONTEXT,
    "id": f"{ALICE}#follows/1/undo",
    "type": "Undo",
    "actor": ALICE,
    "object": FOLLOW,
}

# alice accepting a follow request from bob on the receiving server
ACCEPT_FOLLOW = {
    "@context": CONTEXT,
    "id": f"{ALICE}#accepts/1",
    "type": "Accept",
    "actor": ALICE,
    "object": {
        "id": "https://local.example/u/bob/#follows/1",
        "type": "Follow",
        "actor": "https://local.example/u/bob/",
        "object": ALICE,
    },
}


def signed(payload, profile, key):
    payload = copy.deepcopy(payload)
    create_ld_signature(payload, SimpleNamespace(id=profile.id, private_key=key.export_key().decode()))
    return payload


async def get_profile_by_key_id(key_id=None, **kwargs):
    if key_id == f"{ALICE}#main-key":
        return ALICE_PROFILE
    if key_id == f"{MALLORY}#main-key":
        return MALLORY_PROFILE
    return None


@pytest.fixture(autouse=True)
def mock_remote():
    """Profiles are only found locally, and fetching anything from its origin fails."""
    with patch("federation.entities.activitypub.ldsigning.get_profile", side_effect=get_profile_by_key_id), \
            patch("federation.entities.activitypub.ldsigning.retrieve_and_parse_document",
                  new_callable=AsyncMock, return_value=None), \
            patch("federation.entities.activitypub.models.retrieve_and_parse_document",
                  new_callable=AsyncMock, return_value=None), \
            patch("federation.entities.activitypub.models.get_profile_or_entity",
                  new_callable=AsyncMock, return_value=None), \
            patch.object(models.Follow, "post_receive", new_callable=AsyncMock):
        yield


class TestRelayedPayloads:
    async def test_create__signed_by_actor__accepted(self):
        entities = await message_to_objects(signed(CREATE_NOTE, ALICE_PROFILE, ALICE_KEY), MALLORY)
        assert len(entities) == 1
        assert isinstance(entities[0], Post)
        assert entities[0].actor_id == ALICE

    async def test_create__signed_by_actor_then_changed__rejected(self):
        # Checks this test setup does verify signatures
        payload = signed(CREATE_NOTE, ALICE_PROFILE, ALICE_KEY)
        payload["object"]["content"] = "<p>changed after signing</p>"
        entities = await message_to_objects(payload, MALLORY)
        assert entities == []

    async def test_create__signed_by_other_actor__rejected(self):
        entities = await message_to_objects(signed(CREATE_NOTE, MALLORY_PROFILE, MALLORY_KEY), MALLORY)
        assert entities == []

    async def test_delete__signed_by_other_actor__rejected(self):
        entities = await message_to_objects(signed(DELETE_NOTE, MALLORY_PROFILE, MALLORY_KEY), MALLORY)
        assert entities == []

    async def test_delete_person__signed_by_other_actor__rejected(self):
        entities = await message_to_objects(signed(DELETE_PERSON, MALLORY_PROFILE, MALLORY_KEY), MALLORY)
        assert entities == []

    async def test_update_person__sent_by_actor__accepted(self):
        entities = await message_to_objects(copy.deepcopy(UPDATE_PERSON), ALICE)
        assert len(entities) == 1
        assert isinstance(entities[0], Profile)
        assert entities[0].id == ALICE

    async def test_update_person__unsigned__rejected(self):
        entities = await message_to_objects(copy.deepcopy(UPDATE_PERSON), MALLORY)
        assert entities == []

    async def test_update_person__signed_by_other_actor__rejected(self):
        entities = await message_to_objects(signed(UPDATE_PERSON, MALLORY_PROFILE, MALLORY_KEY), MALLORY)
        assert entities == []

    async def test_follow__unsigned__rejected(self):
        entities = await message_to_objects(copy.deepcopy(FOLLOW), MALLORY)
        assert entities == []

    async def test_accept_follow__sent_by_actor__accepted(self):
        entities = await message_to_objects(copy.deepcopy(ACCEPT_FOLLOW), ALICE)
        assert len(entities) == 1
        assert isinstance(entities[0], Accept)
        assert entities[0].actor_id == ALICE

    async def test_accept_follow__unsigned__rejected(self):
        entities = await message_to_objects(copy.deepcopy(ACCEPT_FOLLOW), MALLORY)
        assert entities == []

    async def test_undo_follow__unsigned__rejected(self):
        entities = await message_to_objects(copy.deepcopy(UNDO_FOLLOW), MALLORY)
        assert entities == []
