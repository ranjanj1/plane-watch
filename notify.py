"""Push to your phone via ntfy."""
import requests

from config import NTFY_BASE_URL, NTFY_TOPIC


def _hdr(value):
    """ntfy header values must be latin-1; message bodies can stay UTF-8."""
    return (str(value).replace("—", "-").replace("–", "-")
            .encode("latin-1", "replace").decode("latin-1"))


def send(message, title="Plane watch", priority="default", tags=None, timeout=10):
    if not NTFY_TOPIC:
        raise RuntimeError("NTFY_TOPIC not set (see .env)")
    headers = {"Title": _hdr(title), "Priority": priority}
    if tags:
        headers["Tags"] = _hdr(",".join(tags))
    resp = requests.post(f"{NTFY_BASE_URL}/{NTFY_TOPIC}",
                         data=message.encode("utf-8"), headers=headers, timeout=timeout)
    resp.raise_for_status()
    return resp.status_code
