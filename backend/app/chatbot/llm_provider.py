"""
Configurable Multi-Provider LLM Client over `httpx` (Google Gemini + OpenAI-Compatible).

Keeps all API keys strictly in backend environment variables:
- Google Gemini: GEMINI_API_KEY or GOOGLE_API_KEY (optional GEMINI_MODEL, default gemini-2.5-flash)
- OpenAI-compatible: OPENAI_API_KEY or LLM_API_KEY, LLM_BASE_URL, LLM_MODEL

Never exposes keys to the frontend and falls back gracefully on network/API errors.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Optional, Tuple

import httpx

from utils.logger import get_logger

logger = get_logger(__name__)

_BACKEND_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


class LLMProvider:
    def __init__(self) -> None:
        self._runtime_provider: Optional[str] = None
        self._runtime_api_key: Optional[str] = None
        self._runtime_model: Optional[str] = None
        self._runtime_base_url: Optional[str] = None
        self._last_error: Optional[str] = None
        self._verified: Optional[bool] = None
        self._available_models: List[str] = []

    @property
    def last_error(self) -> Optional[str]:
        return self._last_error

    @property
    def is_verified(self) -> Optional[bool]:
        return self._verified

    @property
    def available_models(self) -> List[str]:
        return list(self._available_models)

    def _resolve_settings(self) -> Tuple[str, str, str, str]:
        """Returns (provider_kind, api_key, model, base_url) dynamically from runtime/env."""
        forced = (self._runtime_provider or os.getenv("LLM_PROVIDER", "")).strip().lower()
        gemini_key = (
            self._runtime_api_key if forced == "gemini" else ""
        ) or (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
        openai_key = (
            self._runtime_api_key if forced == "openai" else ""
        ) or (os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or "").strip()

        # Auto-detect Google API keys (start with AIza) even if placed in LLM_API_KEY
        if not gemini_key and openai_key.startswith("AIza"):
            gemini_key = openai_key
            openai_key = ""

        if forced == "gemini" or (gemini_key and forced != "openai"):
            model = (
                self._runtime_model
                or os.getenv("GEMINI_MODEL")
                or (os.getenv("LLM_MODEL") if os.getenv("LLM_MODEL", "").startswith("gemini") else "")
                or "gemini-flash-lite-latest"
            ).strip()
            base_url = (self._runtime_base_url or os.getenv("GEMINI_BASE_URL") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
            return "google_gemini", gemini_key, model, base_url

        base_url = (self._runtime_base_url or os.getenv("LLM_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        model = (self._runtime_model or os.getenv("LLM_MODEL") or "gpt-4o-mini").strip()
        return ("openai_compatible" if openai_key else "grounded_local_fallback"), openai_key, model, base_url

    @property
    def is_configured(self) -> bool:
        _, key, _, _ = self._resolve_settings()
        return bool(key)

    @property
    def provider_name(self) -> str:
        kind, key, _, base_url = self._resolve_settings()
        if not key:
            return "grounded_local_fallback"
        if kind == "google_gemini":
            return "google_gemini"
        return "openai_compatible" if "openai.com" in base_url else "custom_openai_endpoint"

    @property
    def model(self) -> str:
        _, _, m, _ = self._resolve_settings()
        return m

    def configure(
        self,
        *,
        provider: str = "gemini",
        api_key: str,
        model: Optional[str] = None,
        base_url: Optional[str] = None,
        persist_to_env: bool = False,
    ) -> Dict[str, Any]:
        clean_key = api_key.strip()
        if not clean_key:
            raise ValueError("API key cannot be empty.")

        norm_prov = provider.strip().lower()
        if norm_prov in {"google", "gemini", "google_gemini"}:
            self._runtime_provider = "gemini"
            self._runtime_api_key = clean_key
            self._runtime_model = (model or "gemini-flash-lite-latest").strip()
            self._runtime_base_url = base_url.rstrip("/") if base_url else None
            os.environ["GEMINI_API_KEY"] = clean_key
            os.environ["GEMINI_MODEL"] = self._runtime_model
            env_updates = {"GEMINI_API_KEY": clean_key, "GEMINI_MODEL": self._runtime_model}
        else:
            self._runtime_provider = "openai"
            self._runtime_api_key = clean_key
            self._runtime_model = (model or "gpt-4o-mini").strip()
            self._runtime_base_url = base_url.rstrip("/") if base_url else None
            os.environ["LLM_API_KEY"] = clean_key
            os.environ["LLM_MODEL"] = self._runtime_model
            env_updates = {"LLM_API_KEY": clean_key, "LLM_MODEL": self._runtime_model}

        self._last_error = None
        self._verified = None
        self._available_models = []

        if persist_to_env and _BACKEND_ENV_PATH.exists():
            self._upsert_env_file(_BACKEND_ENV_PATH, env_updates)

        return {
            "llm_configured": True,
            "provider": self.provider_name,
            "model": self.model,
        }

    @staticmethod
    def _extract_http_error(resp: httpx.Response, service_label: str) -> str:
        if resp.status_code == 429:
            return f"{service_label} 429 RATE_LIMIT: Quota or rate limit exceeded. Retrying shortly."
        msg = f"{service_label} HTTP {resp.status_code}"
        try:
            body = resp.json()
            err = body.get("error") if isinstance(body, dict) else None
            if isinstance(err, dict):
                status_txt = err.get("status") or ""
                detail_msg = err.get("message") or ""
                msg = f"{service_label} {resp.status_code} {status_txt}: {detail_msg}".strip(": ")
                if resp.status_code == 403 and "generativelanguage.googleapis.com" in resp.text:
                    msg += " (Enable Generative Language API for this key in Google Cloud or create a key at aistudio.google.com/apikey)"
                elif resp.status_code == 401:
                    msg += " (Invalid or revoked API key)"
        except Exception:
            pass
        return msg

    async def verify_connection(self) -> Dict[str, Any]:
        """Verify LLM key auth, rate limits, and selected model availability."""
        kind, api_key, model, base_url = self._resolve_settings()
        if not api_key:
            self._verified = None
            self._last_error = None
            self._available_models = []
            return {"verified": False, "error": "No LLM API key configured.", "available_models": []}

        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                if kind == "google_gemini":
                    models_list: List[str] = []
                    list_resp = await client.get(
                        f"{base_url}/models",
                        headers={"x-goog-api-key": api_key},
                    )
                    if list_resp.status_code in (401, 403, 429):
                        self._verified = False
                        self._last_error = self._extract_http_error(list_resp, "Google Gemini")
                        return {"verified": False, "error": self._last_error, "available_models": []}
                    if list_resp.status_code == 200:
                        try:
                            raw_models = list_resp.json().get("models", [])
                            models_list = [
                                str(m.get("name", "")).replace("models/", "")
                                for m in raw_models
                                if "generateContent" in (m.get("supportedGenerationMethods") or [])
                            ]
                        except Exception:
                            models_list = []
                    self._available_models = models_list[:15]

                    probe_candidates = [model]
                    for alt in ("gemini-flash-lite-latest", "gemini-3.1-flash-lite-preview", "gemini-flash-latest"):
                        if alt not in probe_candidates and (not models_list or alt in models_list):
                            probe_candidates.append(alt)

                    last_err: Optional[str] = None
                    for cand in probe_candidates:
                        resp = await client.post(
                            f"{base_url}/models/{cand}:generateContent",
                            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                            json={
                                "contents": [{"role": "user", "parts": [{"text": "Reply with OK"}]}],
                                "generationConfig": {"maxOutputTokens": 12, "temperature": 0.0},
                            },
                        )
                        if resp.status_code in (401, 403, 429):
                            self._verified = False
                            self._last_error = self._extract_http_error(resp, "Google Gemini")
                            return {"verified": False, "error": self._last_error, "available_models": self._available_models}
                        if resp.status_code == 404:
                            last_err = self._extract_http_error(resp, "Google Gemini")
                            continue
                        if resp.status_code >= 400:
                            last_err = self._extract_http_error(resp, "Google Gemini")
                            continue
                        # Succeeded on cand: auto-select working model if primary gave 404
                        if cand != model:
                            self._runtime_model = cand
                            os.environ["GEMINI_MODEL"] = cand
                            if _BACKEND_ENV_PATH.exists():
                                self._upsert_env_file(_BACKEND_ENV_PATH, {"GEMINI_MODEL": cand})
                        self._verified = True
                        self._last_error = None
                        return {"verified": True, "error": None, "available_models": self._available_models}

                    self._verified = False
                    self._last_error = last_err or f"No compatible Gemini model succeeded from {probe_candidates}."
                    return {"verified": False, "error": self._last_error, "available_models": self._available_models}

                resp = await client.get(
                    f"{base_url}/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                if resp.status_code >= 400:
                    self._verified = False
                    self._last_error = self._extract_http_error(resp, "OpenAI/LLM")
                    return {"verified": False, "error": self._last_error, "available_models": []}
                self._verified = True
                self._last_error = None
                return {"verified": True, "error": None, "available_models": []}
        except httpx.TimeoutException:
            self._verified = False
            self._last_error = "LLM request timed out while verifying connection."
            return {"verified": False, "error": self._last_error, "available_models": self._available_models}
        except httpx.RequestError as exc:
            self._verified = False
            self._last_error = f"LLM network error: {exc}"
            return {"verified": False, "error": self._last_error, "available_models": self._available_models}
        except Exception as exc:
            self._verified = False
            self._last_error = f"LLM verification error: {exc}"
            return {"verified": False, "error": self._last_error, "available_models": self._available_models}

    @staticmethod
    def _upsert_env_file(env_path: Path, updates: Dict[str, str]) -> None:
        lines = env_path.read_text(encoding="utf-8").splitlines()
        remaining = dict(updates)
        new_lines: List[str] = []
        for line in lines:
            replaced = False
            for k, v in list(remaining.items()):
                if line.startswith(f"{k}="):
                    new_lines.append(f"{k}={v}")
                    remaining.pop(k)
                    replaced = True
                    break
            if not replaced:
                new_lines.append(line)
        for k, v in remaining.items():
            new_lines.append(f"{k}={v}")
        env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    @staticmethod
    def _to_gemini_payload(messages: List[Dict[str, str]], temperature: float) -> Dict[str, Any]:
        sys_parts: List[Dict[str, str]] = []
        contents: List[Dict[str, Any]] = []
        for m in messages:
            role = m.get("role", "user")
            text = m.get("content", "")
            if not text:
                continue
            if role == "system":
                sys_parts.append({"text": text})
            else:
                contents.append({
                    "role": "model" if role == "assistant" else "user",
                    "parts": [{"text": text}],
                })
        payload: Dict[str, Any] = {
            "contents": contents or [{"role": "user", "parts": [{"text": "Hello"}]}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": 900},
        }
        if sys_parts:
            payload["system_instruction"] = {"parts": sys_parts}
        return payload

    async def complete(self, messages: List[Dict[str, str]], temperature: float = 0.2) -> Optional[str]:
        kind, api_key, model, base_url = self._resolve_settings()
        if not api_key:
            return None

        if kind == "google_gemini":
            payload = self._to_gemini_payload(messages, temperature)
            candidates = [model]
            for alt in ("gemini-flash-lite-latest", "gemini-3.1-flash-lite-preview", "gemini-flash-latest"):
                if alt not in candidates:
                    candidates.append(alt)
            for candidate_model in candidates:
                url = f"{base_url}/models/{candidate_model}:generateContent"
                try:
                    async with httpx.AsyncClient(timeout=25.0) as client:
                        resp = await client.post(
                            url,
                            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                            json=payload,
                        )
                        if resp.status_code in (401, 403, 429):
                            self._verified = False
                            self._last_error = self._extract_http_error(resp, "Google Gemini")
                            logger.warning(f"Google Gemini completion error ({candidate_model}): {self._last_error}")
                            return None
                        if resp.status_code == 404 and candidate_model != candidates[-1]:
                            self._last_error = self._extract_http_error(resp, "Google Gemini")
                            continue
                        resp.raise_for_status()
                        data = resp.json()
                        parts = data["candidates"][0].get("content", {}).get("parts", [])
                        text = "".join(p.get("text", "") for p in parts).strip()
                        if text:
                            if candidate_model != model:
                                self._runtime_model = candidate_model
                                os.environ["GEMINI_MODEL"] = candidate_model
                            self._verified = True
                            self._last_error = None
                            return text
                        self._last_error = "Google Gemini returned an empty response."
                        return None
                except httpx.TimeoutException:
                    self._last_error = f"Google Gemini request timed out ({candidate_model})."
                    logger.warning(self._last_error)
                except httpx.RequestError as exc:
                    self._last_error = f"Google Gemini network failure: {exc}"
                    logger.warning(self._last_error)
                    return None
                except Exception as exc:
                    self._verified = False
                    self._last_error = str(exc)
                    logger.warning(f"Google Gemini completion failed ({candidate_model}): {exc}")
            return None

        url = f"{base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        payload = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": 700}
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(url, headers=headers, json=payload)
                if resp.status_code in (401, 403, 429):
                    self._verified = False
                    self._last_error = self._extract_http_error(resp, "OpenAI/LLM")
                    logger.warning(self._last_error)
                    return None
                resp.raise_for_status()
                data = resp.json()
                self._verified = True
                self._last_error = None
                return str(data["choices"][0]["message"]["content"]).strip()
        except httpx.TimeoutException:
            self._last_error = "LLM completion request timed out."
            logger.warning(self._last_error)
            return None
        except httpx.RequestError as exc:
            self._last_error = f"LLM network error: {exc}"
            logger.warning(self._last_error)
            return None
        except Exception as exc:
            self._verified = False
            self._last_error = str(exc)
            logger.warning(f"LLM completion failed, using grounded fallback: {exc}")
            return None

    async def stream(self, messages: List[Dict[str, str]], temperature: float = 0.2) -> AsyncGenerator[str, None]:
        kind, api_key, model, base_url = self._resolve_settings()
        if not api_key:
            return

        if kind == "google_gemini":
            payload = self._to_gemini_payload(messages, temperature)
            url = f"{base_url}/models/{model}:streamGenerateContent?alt=sse"
            try:
                async with httpx.AsyncClient(timeout=30.0) as client:
                    async with client.stream(
                        "POST",
                        url,
                        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                        json=payload,
                    ) as resp:
                        if resp.status_code in (401, 403, 429):
                            self._verified = False
                            self._last_error = self._extract_http_error(resp, "Google Gemini")
                            logger.warning(f"Google Gemini stream blocked ({resp.status_code}): {self._last_error}")
                            return
                        resp.raise_for_status()
                        async for line in resp.aiter_lines():
                            if not line.startswith("data: "):
                                continue
                            raw = line[6:].strip()
                            if not raw or raw == "[DONE]":
                                break
                            try:
                                obj = json.loads(raw)
                                parts = obj["candidates"][0]["content"]["parts"]
                                text = "".join(p.get("text", "") for p in parts)
                                if text:
                                    self._verified = True
                                    self._last_error = None
                                    yield text
                            except Exception:
                                continue
                return
            except httpx.ConnectError as exc:
                self._verified = False
                self._last_error = f"Google Gemini network failure: {exc}"
                logger.warning(self._last_error)
                return
            except Exception as exc:
                self._last_error = str(exc)
                logger.warning(f"Google Gemini stream interrupted, falling back to non-streaming: {exc}")
                fallback_text = await self.complete(messages, temperature=temperature)
                if fallback_text:
                    yield fallback_text
                return

        url = f"{base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        payload = {"model": model, "messages": messages, "temperature": temperature, "stream": True, "max_tokens": 700}
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                async with client.stream("POST", url, headers=headers, json=payload) as resp:
                    if resp.status_code in (401, 403, 429):
                        self._verified = False
                        self._last_error = self._extract_http_error(resp, "OpenAI/LLM")
                        logger.warning(self._last_error)
                        return
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line.startswith("data: "):
                            continue
                        chunk = line[6:].strip()
                        if chunk == "[DONE]":
                            break
                        try:
                            obj = json.loads(chunk)
                            delta = obj["choices"][0]["delta"].get("content")
                            if delta:
                                self._verified = True
                                self._last_error = None
                                yield delta
                        except Exception:
                            continue
        except Exception as exc:
            self._verified = False
            self._last_error = str(exc)
            logger.warning(f"LLM stream interrupted: {exc}")
            return


llm_provider = LLMProvider()
