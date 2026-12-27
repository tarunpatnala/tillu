"""Ollama over loopback. Nothing here can reach another machine."""

from __future__ import annotations

import base64
import http.client
import ipaddress
import json
import logging
import re
import threading
import time
from collections.abc import Callable
from urllib.parse import urlsplit

log = logging.getLogger("tillu")

IDLE = 300.0  # seconds. Ollama keeps the model for 30 minutes, unless it was restarted or needed the memory


class ModelError(RuntimeError):
    pass


class BadReply(ModelError, ValueError):
    """The model answered with something that cannot be used, so it is worth asking again."""


class Cancelled(Exception):
    pass


def require_local(url: str) -> tuple[str, int]:
    parts = urlsplit(url)
    host = parts.hostname or ""
    try:
        local = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = False
    if parts.scheme != "http" or not local:
        raise ModelError(f"{url} is not on this Mac. Tillu only sends your screen to http://127.0.0.1.")
    return host, parts.port or 11434


def require_local_model(model: str) -> None:
    # Ollama relays these names to its hosted service, screenshots included.
    if re.search(r"[:-]cloud$", model.lower()):
        raise ModelError(f"{model} runs on Ollama's servers, not on this Mac. Pick a downloaded model.")


class Ollama:
    def __init__(self, url: str, model: str, context: int = 8192, timeout: float = 180,
                 start: Callable[[Callable[[], bool]], bool] = lambda _cancelled: False):
        """`start` is called when Ollama is not running, and returns whether it is now."""
        self.host, self.port = require_local(url)
        self.start = start
        require_local_model(model)
        self.model, self.context, self.timeout = model, context, timeout
        self.last_stats: dict = {}
        self._used = -IDLE  # when the model was last known to be loaded
        self._loading = threading.Lock()

    def _request(self, method: str, path: str, body: dict | None = None, cancelled: Callable[[], bool] = lambda: False,
                 again: bool = True):
        # http.client ignores proxy environment variables, so loopback stays loopback.
        conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
        try:
            conn.request(method, path, json.dumps(body) if body is not None else None,
                         {"Content-Type": "application/json"})
            return conn, conn.getresponse()
        except (OSError, http.client.HTTPException) as e:
            conn.close()
            if again and isinstance(e, ConnectionRefusedError) and self.start(cancelled):  # refused: nothing runs there
                return self._request(method, path, body, cancelled, again=False)
            if cancelled():
                raise Cancelled from e
            raise ModelError(f"Ollama is not answering on {self.host}:{self.port}. Open the Ollama app. ({e})") from e

    def _json(self, method: str, path: str, body: dict | None = None) -> dict:
        conn, resp = self._request(method, path, body)
        try:
            raw = resp.read()
            if resp.status != 200:
                raise ModelError(self._explain(resp.status, raw))
            return json.loads(raw or b"{}")
        finally:
            conn.close()

    def _explain(self, status: int, raw: bytes) -> str:
        try:
            text = json.loads(raw).get("error", "")
        except ValueError:
            text = raw.decode("utf-8", "replace")
        if status == 404:
            return f"The model {self.model} is not downloaded. Run: ollama pull {self.model}"
        return f"Ollama error {status}: {text[:300]}"

    def version(self) -> str:
        return self._json("GET", "/api/version").get("version", "0.0")

    def installed(self) -> list[str]:
        return [m["name"] for m in self._json("GET", "/api/tags").get("models", [])]

    def capabilities(self) -> list[str]:
        return self._json("POST", "/api/show", {"model": self.model}).get("capabilities", [])

    def warm(self) -> None:
        """Load the model so the first request does not pay for it."""
        with self._loading:
            self._load()

    def _load(self) -> None:
        self._json("POST", "/api/generate", {"model": self.model, "keep_alive": "30m",
                                             "options": {"num_ctx": self.context}})
        self._used = time.monotonic()

    def get_ready(self) -> None:
        """Load it in the background if it may be gone, while you still speak. When that fails, the request will say so."""
        if time.monotonic() - self._used < IDLE or not self._loading.acquire(blocking=False):
            return

        def work() -> None:
            try:
                self._load()
            except Exception as e:
                log.info("loading the model early: %s", e)
            finally:
                self._loading.release()

        threading.Thread(target=work, name="model", daemon=True).start()

    def chat(self, system: str, user: str, image: bytes | None, schema: dict,
             cancelled: Callable[[], bool] = lambda: False,
             on_text: Callable[[str], None] = lambda _t: None) -> dict:
        message: dict = {"role": "user", "content": user}
        if image is not None:
            message["images"] = [base64.b64encode(image).decode()]
        body = {
            "model": self.model, "stream": True, "think": False, "format": schema, "keep_alive": "30m",
            "messages": [{"role": "system", "content": system}, message],
            "options": {"temperature": 0, "num_ctx": self.context, "num_predict": 900},  # a text of 2000 characters fits
        }
        conn, resp = self._request("POST", "/api/chat", body, cancelled)
        text, cut = "", False
        try:
            if resp.status != 200:
                raise ModelError(self._explain(resp.status, resp.read()))
            for line in resp:
                if cancelled():
                    raise Cancelled  # closing the connection makes Ollama stop generating
                if not line.strip():
                    continue
                chunk = json.loads(line)
                if chunk.get("error"):
                    raise ModelError(chunk["error"])
                text += chunk.get("message", {}).get("content", "")
                on_text(text)
                if chunk.get("done"):
                    cut = chunk.get("done_reason") == "length"
                    self._used = time.monotonic()
                    self.last_stats = {k: v for k, v in chunk.items() if k.endswith(("_count", "_duration"))}
        except (OSError, http.client.HTTPException) as e:
            raise ModelError(f"The connection to Ollama broke: {e}") from e
        finally:
            conn.close()
        try:
            reply = json.loads(text)
        except ValueError:
            reply = None
        if not isinstance(reply, dict):
            raise BadReply("The model's reply was cut off because it was too long" if cut else
                           f"The model did not return JSON: {text[:200]!r}")
        return reply
