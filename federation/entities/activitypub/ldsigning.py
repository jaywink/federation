import datetime
import logging
import math
import re
from base64 import b64encode, b64decode
from copy import copy
from funcy import omit
from pyld import jsonld

from Crypto.Hash import SHA256
from Crypto.PublicKey.RSA import import_key, RsaKey
from Crypto.Signature import pkcs1_15

from federation.entities.utils import get_profile
from federation.utils.activitypub import retrieve_and_parse_document


logger = logging.getLogger("federation")


def create_ld_signature(obj, author):
    # Use models.Signature? Maybe overkill...
    now = datetime.datetime.now(tz=datetime.UTC)
    sig = {
        'created': now.isoformat(timespec='seconds'),
        'expires': (now + datetime.timedelta(days=2)).isoformat(timespec='seconds'),
        'creator': f'{author.id}#main-key',
        '@context': 'https://w3id.org/security/v1'
    }

    try:
        signer = pkcs1_15.new(author.private_key if isinstance(author.private_key, RsaKey) else import_key(author.private_key))
    except (ValueError, TypeError) as exc:
        logger.warning('ld_signature - %s', exc)
        return None

    sig_digest = hash(sig)
    obj_digest = hash(obj)
    digest = (sig_digest + obj_digest).encode('utf-8')

    signature = signer.sign(SHA256.new(digest))
    sig.update({'type': 'RsaSignature2017', 'signatureValue': b64encode(signature).decode()})
    sig.pop('@context')

    obj.update({'signature': sig})


async def verify_ld_signature(payload):
    """
    Verify inbound payload LD signature
    """
    signature = copy(payload.get('signature', None))
    if not signature:
        logger.warning('ld_signature - No signature in %s', payload.get("id", "the payload"))
        return None

    # check if expired, with a default expiry set to 2 days
    expires = signature.get('expires')
    if expires:
        expires = datetime.datetime.fromisoformat(expires)
    else:
        expires = datetime.datetime.fromisoformat(signature.get('created')) + datetime.timedelta(days=2)
    if expires < datetime.datetime.now(tz=datetime.UTC):
        raise ValueError('ld_signature - Signature is expired')

    # retrieve the author's public key
    profile = await get_profile(key_id=signature.get('creator'))
    if not profile:
        profile = await retrieve_and_parse_document(signature.get('creator'))
    if not profile:
        raise ValueError('ld_signature - Failed to retrieve profile for %s', signature.get("creator"))
    pkey = import_key(profile.public_key)
    verifier = pkcs1_15.new(pkey)

    # Compute digests and verify signature
    sig = omit(signature, ('type', 'signatureValue'))
    sig.update({'@context': 'https://w3id.org/security/v1'})
    sig_digest = hash(sig)
    obj = omit(payload, 'signature')
    obj_digest = hash(obj)
    digest = (sig_digest + obj_digest).encode('utf-8')

    sig_value = b64decode(signature.get('signatureValue'))
    verifier.verify(SHA256.new(digest), sig_value)
    logger.debug('ld_signature - %s has a valid signature', payload.get("id"))
    return profile.id


def hash(obj):
    nquads = NormalizedDoubles().normalize(obj, options={'format': 'application/nquads', 'algorithm': 'URDNA2015'})
    return SHA256.new(nquads.encode('utf-8')).hexdigest()


# We need this to ensure the digests are identical.
class NormalizedDoubles(jsonld.JsonLdProcessor):
    def _object_to_rdf(self, item, issuer, triples, rdfDirection):
        value = item['@value'] if jsonld._is_value(item) else None
        # The ruby rdf_normalize library turns floats with a zero fraction into integers.
        if isinstance(value, float) and value == math.floor(value):
            item['@value'] = math.floor(value)
        obj = super()._object_to_rdf(item, issuer, triples, rdfDirection)
        # This is to address https://github.com/digitalbazaar/pyld/issues/175
        if obj and obj.get('datatype') == jsonld.XSD_DOUBLE:
            obj['value'] = re.sub(r'(\d)0*E\+?(-)?0*(\d)', r'\1E\2\3', obj['value'])
        return obj
