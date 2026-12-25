import commonmark
import pytest
from unittest.mock import patch, AsyncMock
from datetime import datetime
from pprint import pprint
from types import SimpleNamespace

# noinspection PyPackageRequirements
from Crypto.PublicKey import RSA
from Crypto.PublicKey.RSA import RsaKey

from federation.entities.activitypub.models import context_manager
import federation.entities.activitypub.models as models
from federation.entities.activitypub.ldsigning import verify_ld_signature
from federation.entities.activitypub.mappers import get_outbound_entity
from federation.entities.activitypub.models import Accept, Image
from federation.entities.base import Retraction
from federation.protocols.enums import ProtocolType
from federation.tests.fixtures.keys import PUBKEY
from federation.types import UserType


class TestEntitiesConvertToAS2:
    def test_accept_to_as2(self, activitypubaccept):
        result = activitypubaccept.to_as2()
        assert result == {
            "@context": context_manager.build_context(activitypubaccept),
            "id": "https://localhost/accept",
            "type": "Accept",
            "actor": "https://localhost/profile",
            "object": {
                "id": "https://localhost/follow",
                "type": "Follow",
                "actor": "https://localhost/profile",
                "object": "https://example.com/profile",
            },
        }

    def test_announce_to_as2(self, activitypubannounce):
        result = activitypubannounce.to_as2()
        assert result == {
            "@context": context_manager.build_context(activitypubannounce),
            "id": "http://127.0.0.1:8000/post/123456/#create",
            "type": "Announce",
            "actor": "http://127.0.0.1:8000/profile/123456/",
            "object": "http://127.0.0.1:8000/post/012345/",
            'published': '2019-08-05T00:00:00',
        }

    async def test_comment_to_as2(self, activitypubcomment):
        await activitypubcomment.pre_send()
        result = activitypubcomment.to_as2()
        assert result == {
            '@context': context_manager.build_context(activitypubcomment),
            'type': 'Create',
            'id': 'http://127.0.0.1:8000/post/123456/#create',
            'actor': 'http://127.0.0.1:8000/profile/123456/',
            'object': {
                'id': 'http://127.0.0.1:8000/post/123456/',
                'type': 'Note',
                'url': 'http://127.0.0.1:8000/post/123456/',
                'attributedTo': 'http://127.0.0.1:8000/profile/123456/',
                'content': '<p>raw_content</p>',
                'published': '2019-04-27T00:00:00',
                'inReplyTo': 'http://127.0.0.1:8000/post/012345/',
                'sensitive': False,
                'source': {
                    'content': 'raw_content',
                    'mediaType': 'text/markdown',
                },
            },
            'published': '2019-04-27T00:00:00',
        }

    # Now handled by the client app
    @pytest.mark.skip
    def test_comment_to_as2__url_in_raw_content(self, activitypubcomment):
        activitypubcomment.raw_content = 'raw_content http://example.com'
        activitypubcomment.rendered_content = process_text_links(
            commonmark.commonmark(activitypubcomment.raw_content).strip())
        activitypubcomment.pre_send()
        result = activitypubcomment.to_as2()
        assert result == {
            '@context': context_manager.build_context(activitypubcomment),
            'type': 'Create',
            'id': 'http://127.0.0.1:8000/post/123456/#create',
            'actor': 'http://127.0.0.1:8000/profile/123456/',
            'object': {
                'id': 'http://127.0.0.1:8000/post/123456/',
                'type': 'Note',
                'url': 'http://127.0.0.1:8000/post/123456/',
                'attributedTo': 'http://127.0.0.1:8000/profile/123456/',
                'content': '<p>raw_content <a href="http://example.com" rel="nofollow" target="_blank">'
                           'http://example.com</a></p>',
                'published': '2019-04-27T00:00:00',
                'inReplyTo': 'http://127.0.0.1:8000/post/012345/',
                'sensitive': False,
                'source': {
                    'content': 'raw_content http://example.com',
                    'mediaType': 'text/markdown',
                },
            },
            'published': '2019-04-27T00:00:00',
        }

    def test_follow_to_as2(self, activitypubfollow):
        result = activitypubfollow.to_as2()
        assert result == {
            "@context": context_manager.build_context(activitypubfollow),
            "id": "https://localhost/follow",
            "type": "Follow",
            "actor": "https://localhost/profile",
            "object": "https://example.com/profile"
        }

    def test_follow_to_as2__undo(self, activitypubundofollow):
        result = activitypubundofollow.to_as2()
        result["id"] = "https://localhost/undo"  # Real object will have a random UUID postfix here
        result["object"]["id"] = "https://localhost/follow"  # Real object will have a random UUID postfix here
        assert result == {
            "@context": context_manager.build_context(activitypubundofollow),
            "id": "https://localhost/undo",
            "type": "Undo",
            "actor": "https://localhost/profile",
            "object": {
                "id": "https://localhost/follow",
                "type": "Follow",
                "actor": "https://localhost/profile",
                "object": "https://example.com/profile",
            }
        }

    async def test_post_to_as2(self, activitypubpost):
        activitypubpost.rendered_content = commonmark.commonmark(activitypubpost.raw_content).strip()
        await activitypubpost.pre_send()
        result = activitypubpost.to_as2()
        assert result == {
            '@context': context_manager.build_context(activitypubpost),
            'type': 'Create',
            'id': 'http://127.0.0.1:8000/post/123456/#create',
            'actor': 'http://127.0.0.1:8000/profile/123456/',
            'cc': ['https://http://127.0.0.1:8000/profile/123456/followers/'],
            'to': ['https://www.w3.org/ns/activitystreams#Public'],
            'object': {
                'id': 'http://127.0.0.1:8000/post/123456/',
                'cc': ['https://http://127.0.0.1:8000/profile/123456/followers/'],
                'to': ['https://www.w3.org/ns/activitystreams#Public'],
                'type': 'Note',
                'url': 'http://127.0.0.1:8000/post/123456/',
                'attributedTo': 'http://127.0.0.1:8000/profile/123456/',
                'content': '<h1>raw_content</h1>',
                'published': '2019-04-27T00:00:00',
                'sensitive': False,
                'source': {
                    'content': '# raw_content',
                    'mediaType': 'text/markdown',
                },
            },
            'published': '2019-04-27T00:00:00',
        }

    # TODO: fix this test.
    @pytest.mark.skip
    def test_post_to_as2__with_mentions(self, activitypubpost_mentions):
        activitypubpost_mentions.pre_send()
        result = activitypubpost_mentions.to_as2()
        assert result == {
            '@context': context_manager.build_context(activitypubpost_mentions),
            'type': 'Create',
            'id': 'http://127.0.0.1:8000/post/123456/#create',
            'actor': 'http://127.0.0.1:8000/profile/123456/',
            'object': {
                'id': 'http://127.0.0.1:8000/post/123456/',
                'type': 'Note',
                'url': 'http://127.0.0.1:8000/post/123456/',
                'attributedTo': 'http://127.0.0.1:8000/profile/123456/',
                'content': '<h1>raw_content</h1>\n<p>@{someone@localhost.local} @<a class="mention" '
                           'href="http://localhost.local/someone" rel="nofollow" target="_blank">'
                           '<span>Bob Bobértson</span></a></p>',
                'published': '2019-04-27T00:00:00',
                'sensitive': False,
                'tag': [
                    {
                        "type": "Mention",
                        "href": "http://localhost.local/someone",
                        "name": "http://localhost.local/someone",
                    },
                    {
                        "type": "Mention",
                        "href": "jaywink@localhost.local",
                        "name": "jaywink@localhost.local",
                    },
                    {
                        "type": "Mention",
                        "href": "someone@localhost.local",
                        "name": "someone@localhost.local",
                    },
                ],
                'source': {
                    'content': '# raw_content\n\n@{someone@localhost.local} @{http://localhost.local/someone}',
                    'mediaType': 'text/markdown',
                },
            },
            'published': '2019-04-27T00:00:00',
        }

    async def test_post_to_as2__with_tags(self, activitypubpost_tags):
        activitypubpost_tags.rendered_content = '<h1>raw_content</h1>\n' \
            '<p><a class="hashtag" ' \
            'href="https://example.com/tag/foobar/" rel="noopener ' \
            'noreferrer nofollow" ' \
            'target="_blank">#<span>foobar</span></a>\n' \
            '<a class="hashtag" ' \
            'href="https://example.com/tag/barfoo/" rel="noopener ' \
            'noreferrer nofollow" ' \
            'target="_blank">#<span>barfoo</span></a></p>'
        await activitypubpost_tags.pre_send()
        result = activitypubpost_tags.to_as2()
        assert result == {
            '@context': context_manager.build_context(activitypubpost_tags),
            'type': 'Create',
            'id': 'http://127.0.0.1:8000/post/123456/#create',
            'actor': 'http://127.0.0.1:8000/profile/123456/',
            'object': {
                'id': 'http://127.0.0.1:8000/post/123456/',
                'type': 'Note',
                'url': 'http://127.0.0.1:8000/post/123456/',
                'attributedTo': 'http://127.0.0.1:8000/profile/123456/',
                'content': '<h1>raw_content</h1>\n'
                           '<p><a class="hashtag" '
                           'href="https://example.com/tag/foobar/" rel="noopener '
                           'noreferrer nofollow" '
                           'target="_blank">#<span>foobar</span></a>\n'
                           '<a class="hashtag" '
                           'href="https://example.com/tag/barfoo/" rel="noopener '
                           'noreferrer nofollow" '
                           'target="_blank">#<span>barfoo</span></a></p>',
                'published': '2019-04-27T00:00:00',
                'sensitive': False,
                'tag': [
                    {
                        "type": "Hashtag",
                        "href": "https://example.com/tag/barfoo/",
                        "name": "#barfoo",
                    },
                    {
                        "type": "Hashtag",
                        "href": "https://example.com/tag/foobar/",
                        "name": "#foobar",
                    },
                ],
                'source': {
                    'content': '# raw_content\n#foobar\n#barfoo',
                    'mediaType': 'text/markdown',
                },
            },
            'published': '2019-04-27T00:00:00',
        }

    async def test_post_to_as2__with_images(self, activitypubpost_images):
        activitypubpost_images.rendered_content = '<p>raw_content</p>'
        await activitypubpost_images.pre_send()
        result = activitypubpost_images.to_as2()
        assert result == {
            '@context': context_manager.build_context(activitypubpost_images),
            'type': 'Create',
            'id': 'http://127.0.0.1:8000/post/123456/#create',
            'actor': 'http://127.0.0.1:8000/profile/123456/',
            'object': {
                'id': 'http://127.0.0.1:8000/post/123456/',
                'type': 'Note',
                'url': 'http://127.0.0.1:8000/post/123456/',
                'attributedTo': 'http://127.0.0.1:8000/profile/123456/',
                'content': '<p>raw_content</p>',
                'published': '2019-04-27T00:00:00',
                'sensitive': False,
                'attachment': [
                    {
                        'type': 'Image',
                        'mediaType': 'image/jpeg',
                        'url': 'foobar',
                        'pyfed:inlineImage': False,
                    },
                    {
                        'type': 'Image',
                        'mediaType': 'image/jpeg',
                        'name': 'spam and eggs',
                        'url': 'barfoo',
                        'pyfed:inlineImage': False,
                    },
                ],
                'source': {
                    'content': 'raw_content',
                    'mediaType': 'text/markdown',
                },
            },
            'published': '2019-04-27T00:00:00',
        }

    async def test_post_to_as2__with_diaspora_guid(self, activitypubpost_diaspora_guid):
        activitypubpost_diaspora_guid.rendered_content = '<p>raw_content</p>'
        await activitypubpost_diaspora_guid.pre_send()
        result = activitypubpost_diaspora_guid.to_as2()
        assert result == {
            '@context': context_manager.build_context(activitypubpost_diaspora_guid),
            'type': 'Create',
            'id': 'http://127.0.0.1:8000/post/123456/#create',
            'actor': 'http://127.0.0.1:8000/profile/123456/',
            'object': {
                'id': 'http://127.0.0.1:8000/post/123456/',
                'diaspora:guid': 'totallyrandomguid',
                'type': 'Note',
                'url': 'http://127.0.0.1:8000/post/123456/',
                'attributedTo': 'http://127.0.0.1:8000/profile/123456/',
                'content': '<p>raw_content</p>',
                'published': '2019-04-27T00:00:00',
                'sensitive': False,
                'source': {
                    'content': 'raw_content',
                    'mediaType': 'text/markdown',
                },
            },
            'published': '2019-04-27T00:00:00',
        }

    # noinspection PyUnusedLocal
    @patch.object(Image, 'get_media_type', return_value="image/jpeg")
    async def test_profile_to_as2(self, mock_get, activitypubprofile):
        await activitypubprofile.icon.validate()
        result = activitypubprofile.to_as2()
        assert result == {
            "@context": context_manager.build_context(activitypubprofile),
            "endpoints": {
                "sharedInbox": "https://example.com/public",
            },
            "followers": "https://example.com/bob/followers/",
            "following": "https://example.com/bob/following/",
            "id": "https://example.com/bob",
            "inbox": "https://example.com/bob/private",
            "manuallyApprovesFollowers": False,
            "name": "Bob Bobertson",
            "outbox": "https://example.com/bob/outbox/",
            "publicKey": {
                "id": "https://example.com/bob#main-key",
                "owner": "https://example.com/bob",
                "publicKeyPem": PUBKEY,
            },
            'published': '2022-09-06T00:00:00',
            "type": "Person",
            "url": "https://example.com/bob-bobertson",
            "summary": "foobar",
            "icon": {
                "type": "Image",
                "url": "urllarge",
                "mediaType": "image/jpeg",
                "pyfed:inlineImage": False,
            }
        }

    # noinspection PyUnusedLocal
    @patch.object(Image, 'get_media_type', new_callable=AsyncMock, return_value="image/jpeg")
    async def test_profile_to_as2__with_diaspora_guid(self, mock_get, activitypubprofile_diaspora_guid):
        await activitypubprofile_diaspora_guid.icon.validate()
        result = activitypubprofile_diaspora_guid.to_as2()
        assert result == {
            "@context": context_manager.build_context(activitypubprofile_diaspora_guid),
            "endpoints": {
                "sharedInbox": "https://example.com/public",
            },
            "followers": "https://example.com/bob/followers/",
            "following": "https://example.com/bob/following/",
            "id": "https://example.com/bob",
            "diaspora:guid": "totallyrandomguid",
            "diaspora:handle": "bob@example.com",
            "inbox": "https://example.com/bob/private",
            "manuallyApprovesFollowers": False,
            "name": "Bob Bobertson",
            "outbox": "https://example.com/bob/outbox/",
            "publicKey": {
                "id": "https://example.com/bob#main-key",
                "owner": "https://example.com/bob",
                "publicKeyPem": PUBKEY,
            },
            'published': '2022-09-06T00:00:00',
            "type": "Person",
            "url": "https://example.com/bob-bobertson",
            "summary": "foobar",
            "icon": {
                "type": "Image",
                "url": "urllarge",
                "mediaType": "image/jpeg",
                "pyfed:inlineImage": False,
            }
        }

    async def test_retraction_to_as2(self, activitypubretraction):
        result = activitypubretraction.to_as2()
        assert result == {
            '@context': context_manager.build_context(activitypubretraction),
            'type': 'Delete',
            'id': 'http://127.0.0.1:8000/post/123456/#delete',
            'actor': 'http://127.0.0.1:8000/profile/123456/',
            'object': {
                'id': 'http://127.0.0.1:8000/post/123456/',
                'type': 'Tombstone',
            },
            'published': '2019-04-27T00:00:00',
        }

    async def test_retraction_to_as2__announce(self, activitypubretraction_announce):
        result = activitypubretraction_announce.to_as2()
        assert result == {
            '@context': context_manager.build_context(activitypubretraction_announce),
            'type': 'Undo',
            'id': 'http://127.0.0.1:8000/post/123456/#delete',
            'actor': 'http://127.0.0.1:8000/profile/123456/',
            'object': {
                'actor': 'http://127.0.0.1:8000/profile/123456/',
                'id': 'http://127.0.0.1:8000/post/123456/activity',
                'object': 'http://127.0.0.1:8000/post/123456',
                'type': 'Announce',
                'published': '2019-04-27T00:00:00',
            },
        }


class TestEntitiesPostReceive:
    @patch("federation.entities.activitypub.models.retrieve_and_parse_profile", autospec=True)
    @patch("federation.entities.activitypub.models.handle_send", autospec=True)
    async def test_follow_post_receive__sends_correct_accept_back(
            self, mock_send, mock_retrieve, activitypubfollow, profile
    ):
        mock_retrieve.return_value = profile
        await activitypubfollow.post_receive()
        args, kwargs = mock_send.call_args_list[0]
        assert isinstance(args[0], Accept)
        assert args[0].activity_id.startswith("https://example.com/profile#accept-")
        assert args[0].actor_id == "https://example.com/profile"
        assert args[0].target_id == "https://localhost/follow"
        assert isinstance(args[1], UserType)
        assert args[1].id == "https://example.com/profile"
        assert isinstance(args[1].private_key, RsaKey)
        assert kwargs['recipients'] == [{
            "endpoint": "https://example.com/bob/private",
            "fid": "https://localhost/profile",
            "protocol": "activitypub",
            "protocols": [ProtocolType.ACTIVITYPUB, ProtocolType.DIASPORA],
            "public": False,
        }]


class TestEntitiesPreSend:
    async def test_post_inline_images_are_attached(self, activitypubpost_embedded_images):
        await activitypubpost_embedded_images.pre_send()
        assert len(activitypubpost_embedded_images._children) == 4
        image = activitypubpost_embedded_images._children[0]
        assert image.url == "https://example.com/media/uploads/2019/07/16/daa24d89-cedf-4fc7-bad8-74a902541476.jpeg"
        assert image.name == ""
        assert image.inline
        image = activitypubpost_embedded_images._children[1]
        assert image.url == "https://jasonrobinson.me/media/uploads/2019/07/16/daa24d89-cedf-4fc7-bad8-74a902541477.png"
        assert image.name == ""
        assert image.inline
        image = activitypubpost_embedded_images._children[2]
        assert image.url == "https://jasonrobinson.me/media/uploads/2019/07/16/daa24d89-cedf-4fc7-bad8-74a902541478.gif"
        assert image.name == "foobar"
        assert image.inline
        image = activitypubpost_embedded_images._children[3]
        assert image.url == "https://jasonrobinson.me/media/uploads/2019/07/16/daa24d89-cedf-4fc7-bad8-74a902541479.jpg"
        assert image.name == "foobar barfoo"
        assert image.inline


class TestEntitiesSignAS2:
    """
    Models or bases define a `must_be_signed`. This test class ensures we notice if the expectation of
    what is signed and what is not signed changes. Thus, this class defines the signed models explicitly.
    """
    KEY = RSA.generate(2048)
    SENDER = SimpleNamespace(id="http://127.0.0.1:8000/profile/123456/", private_key=KEY.export_key().decode())
    SIGNED_MODELS = {
        models.Note, models.Post, models.Comment, models.Page, models.Article, models.Video,
        models.Tombstone, models.Delete, models.Update,
    }

    @pytest.mark.parametrize("name", sorted(
        name for name in models.MODEL_NAMES.values()
        if isinstance(getattr(models, name), type) and issubclass(getattr(models, name), models.Object)
    ))
    def test_must_be_signed__per_model(self, name):
        cls = getattr(models, name)
        assert cls.must_be_signed is (cls in self.SIGNED_MODELS)

    async def sign(self, entity):
        result = entity.sign_as2(sender=self.SENDER)
        assert result is entity.outbound_doc
        return result

    async def assert_signed(self, result, expected_type):
        assert result["type"] == expected_type
        assert result["signature"]["type"] == "RsaSignature2017"
        assert result["signature"]["creator"] == f"{self.SENDER.id}#main-key"
        with patch("federation.entities.activitypub.ldsigning.get_profile", new_callable=AsyncMock,
                   return_value=SimpleNamespace(id=self.SENDER.id,
                                                public_key=self.KEY.publickey().export_key().decode())):
            assert await verify_ld_signature(result) == self.SENDER.id

    def assert_not_signed(self, result, expected_type):
        assert result["type"] == expected_type
        assert "signature" not in result

    async def test_post__signed(self, activitypubpost):
        activitypubpost.rendered_content = commonmark.commonmark(activitypubpost.raw_content).strip()
        await activitypubpost.pre_send()
        await self.assert_signed(await self.sign(activitypubpost), "Create")

    async def test_post__edited__signed(self, activitypubpost):
        activitypubpost.rendered_content = commonmark.commonmark(activitypubpost.raw_content).strip()
        activitypubpost.times = {"created": activitypubpost.created_at, "edited": True,
                                 "modified": activitypubpost.created_at}
        await activitypubpost.pre_send()
        await self.assert_signed(await self.sign(activitypubpost), "Update")

    async def test_comment__signed(self, activitypubcomment):
        await activitypubcomment.pre_send()
        await self.assert_signed(await self.sign(activitypubcomment), "Create")

    @patch.object(Image, 'get_media_type', return_value="image/jpeg")
    async def test_profile__signed(self, mock_get, activitypubprofile):
        await activitypubprofile.icon.validate()
        activitypubprofile.times = {"created": datetime(2026, 12, 24), "updated": datetime(2026, 12, 25), "edited": True}
        await self.assert_signed(await self.sign(activitypubprofile), "Update")

    async def test_retraction__post__signed(self, activitypubretraction):
        await self.assert_signed(await self.sign(activitypubretraction), "Delete")

    async def test_retraction__profile__signed(self):
        retraction = Retraction(
            target_id="http://127.0.0.1:8000/profile/123456/",
            activity_id="http://127.0.0.1:8000/profile/123456/#delete",
            actor_id="http://127.0.0.1:8000/profile/123456/",
            entity_type="Profile",
        )
        entity = await get_outbound_entity(retraction, None)
        await self.assert_signed(await self.sign(entity), "Delete")

    async def test_retraction__share__not_signed(self, activitypubretraction_announce):
        self.assert_not_signed(await self.sign(activitypubretraction_announce), "Undo")

    async def test_share__not_signed(self, activitypubannounce):
        self.assert_not_signed(await self.sign(activitypubannounce), "Announce")

    async def test_follow__not_signed(self, activitypubfollow):
        self.assert_not_signed(await self.sign(activitypubfollow), "Follow")

    async def test_undo_follow__not_signed(self, activitypubundofollow):
        self.assert_not_signed(await self.sign(activitypubundofollow), "Undo")

    async def test_accept__not_signed(self, activitypubaccept):
        self.assert_not_signed(await self.sign(activitypubaccept), "Accept")

    async def test_no_sender__not_signed(self, activitypubretraction):
        result = activitypubretraction.sign_as2(sender=None)
        self.assert_not_signed(result, "Delete")
