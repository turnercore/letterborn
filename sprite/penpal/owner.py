"""The owner's email address is theirs once they have typed in the code that was mailed to it."""

import secrets

from . import store


def _path():
    return store.data() / "config" / "confirmed.json"


def _record():
    """What is known of the address in the settings now. A new address starts over."""
    address = store.setting("owner.email")
    record = store.read_json(_path(), {})
    return record if address and record.get("address") == address.lower() else {}


def confirmed():
    """The one address they answer, in lower case, or None until it is confirmed."""
    record = _record()
    return record["address"] if record.get("confirmed") else None


def code():
    """What to print in an email to them, or None once the address is confirmed."""
    record = _record()
    address = store.setting("owner.email")
    if not record and address:
        record = {"address": address.lower(), "code": f"{secrets.randbelow(10**6):06}", "confirmed": False}
        store.write_json(_path(), record, 0o600)
    return None if record.get("confirmed") else record.get("code")


def confirm(given):
    record = _record()
    if not record:
        raise ValueError("no code has been sent to your email address yet")
    if not secrets.compare_digest("".join(given.split()).encode(), record["code"].encode()):
        raise ValueError("that is not the code in the email")
    store.write_json(_path(), record | {"confirmed": True}, 0o600)
    return record["address"]
