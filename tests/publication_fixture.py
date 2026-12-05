"""Synthetic authored Bluesky publication for original-publication flow tests."""
import json
from datetime import datetime, timezone


def bsky_body(text='Agent harness evaluation. The harness measures tool-call failures and verification cost.', stamp=None):
    return json.dumps({'feed':[{'post':{
        'uri':'at://did:plc:fixture/app.bsky.feed.post/3lq5abc123456',
        'cid':'fixture','author':{'did':'did:plc:fixture','handle':'thorstenball.com'},
        'record':{'text':text,'createdAt':stamp or datetime.now(timezone.utc).isoformat()},
        'indexedAt':stamp or datetime.now(timezone.utc).isoformat(),
    }}]}).encode()
